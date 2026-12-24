"""Buscador y descargador unificado de recursos 3D libres (CC0 / CC-BY) para Blender 5.3.

Conecta en una sola herramienta sin dependencias externas:
  - Poly Haven API   (modelos GLTF, texturas PBR 2K y HDRIs — 100 % CC0)
  - ambientCG API v2 (miles de texturas PBR y modelos 3D — 100 % CC0)
  - Sketchfab API v3 (modelos 3D descargables CC0/CC-BY, incl. Smithsonian 3D y Scan The World)

Uso:
  python herramientas/buscar_3d_libre.py --buscar "ancient stone wall" --fuente todas --limite 6
  python herramientas/buscar_3d_libre.py --buscar "roman arch" --fuente sketchfab --limite 8
  python herramientas/buscar_3d_libre.py --descargar-ambientcg Bricks075A --res 2K-JPG
  python herramientas/buscar_3d_libre.py --descargar-polyhaven stone_wall --tipo textures --res 2k
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "recursos" / "assets_3d"
HEADERS = {"User-Agent": "FabricaVideoEstudio/2.0 (Blender 5.3 CC0 Asset Finder)"}


def _get_json(url: str, extra_headers: dict[str, str] | None = None, timeout: int = 25) -> dict:
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download(url: str, dest: Path, extra_headers: dict[str, str] | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
    return dest


def buscar_polyhaven(query: str, tipo: str = "all", limite: int = 6) -> list[dict]:
    """Busca en Poly Haven (models, textures, hdris o all — 100 % CC0)."""
    q_terms = [t for t in query.lower().split() if t]
    tipos = ("models", "textures", "hdris") if tipo == "all" else (tipo,)
    out: list[dict] = []
    for t in tipos:
        data = _get_json(f"https://api.polyhaven.com/assets?t={t}")
        for asset_id, info in data.items():
            haystack = " ".join(
                [asset_id, str(info.get("name", "")), " ".join(info.get("tags") or []), " ".join(info.get("categories") or [])]
            ).lower()
            if all(term in haystack for term in q_terms):
                out.append(
                    {
                        "fuente": "Poly Haven",
                        "tipo": t,
                        "id": asset_id,
                        "nombre": info.get("name") or asset_id,
                        "licencia": "CC0",
                        "url": f"https://polyhaven.com/a/{asset_id}",
                        "descarga_directa": True,
                    }
                )
                if len(out) >= limite:
                    return out
    return out


def buscar_ambientcg(query: str, tipo: str = "", limite: int = 6) -> list[dict]:
    """Busca en ambientCG API v2 (Material / 3DModel / HDRI — 100 % CC0)."""
    params: dict[str, str | int] = {
        "q": query,
        "limit": limite,
        "sort": "Popular",
        "include": "downloadData",
    }
    if tipo:
        params["type"] = tipo
    url = "https://ambientcg.com/api/v2/full_json?" + urllib.parse.urlencode(params)
    data = _get_json(url)
    out: list[dict] = []
    for item in data.get("foundAssets") or []:
        aid = item.get("assetId") or ""
        if not aid:
            continue
        dl_attr = []
        for cat in (item.get("downloadFolders") or {}).values():
            for attr in (cat.get("downloadFiletypeCategories") or {}).values():
                for dl in attr.get("downloads") or []:
                    if dl.get("attribute"):
                        dl_attr.append(dl["attribute"])
        out.append(
            {
                "fuente": "ambientCG",
                "tipo": item.get("dataType") or "Material",
                "id": aid,
                "nombre": item.get("displayName") or aid,
                "licencia": "CC0",
                "formatos": sorted(set(dl_attr))[:6],
                "url": item.get("shortLink") or f"https://ambientcg.com/view?id={aid}",
                "descarga_directa": True,
            }
        )
    return out[:limite]


def buscar_sketchfab(query: str, solo_cc0: bool = False, limite: int = 6) -> list[dict]:
    """Busca modelos 3D descargables CC0 / CC-BY en Sketchfab (incl. museos y arquitectura real)."""
    params = {
        "type": "models",
        "q": query,
        "downloadable": "true",
        "licenses": "cc0" if solo_cc0 else "cc0,by",
        "count": min(max(limite, 1), 24),
        "sort_by": "-likeCount",
    }
    url = "https://api.sketchfab.com/v3/search?" + urllib.parse.urlencode(params)
    data = _get_json(url)
    out: list[dict] = []
    for item in data.get("results") or []:
        uid = item.get("uid") or ""
        lic = (item.get("license") or {}).get("slug") or "cc"
        user = (item.get("user") or {}).get("displayName") or "Sketchfab"
        out.append(
            {
                "fuente": "Sketchfab",
                "tipo": "3DModel",
                "id": uid,
                "nombre": (item.get("name") or uid)[:100],
                "autor": user,
                "licencia": lic.upper(),
                "triangulos": int(item.get("faceCount") or 0),
                "url": item.get("viewerUrl") or f"https://sketchfab.com/3d-models/{uid}",
                "descarga_directa": bool(os.environ.get("SKETCHFAB_TOKEN")),
            }
        )
    return out[:limite]


def descargar_ambientcg(asset_id: str, formato: str = "2K-JPG") -> Path:
    """Descarga y extrae un pack PBR o modelo 3D CC0 de ambientCG hacia recursos/assets_3d/."""
    url = "https://ambientcg.com/api/v2/full_json?" + urllib.parse.urlencode(
        {"id": asset_id, "include": "downloadData"}
    )
    data = _get_json(url)
    found = data.get("foundAssets") or []
    if not found:
        raise ValueError(f"Asset '{asset_id}' no encontrado en ambientCG.")
    item = found[0]
    dtype = (item.get("dataType") or "Material").lower()
    dl_url = None
    fallback_url = None
    for folder in (item.get("downloadFolders") or {}).values():
        for cat in (folder.get("downloadFiletypeCategories") or {}).values():
            for dl in cat.get("downloads") or []:
                link = dl.get("downloadLink")
                attr = str(dl.get("attribute") or "")
                if not link:
                    continue
                if fallback_url is None:
                    fallback_url = link
                if attr.lower() == formato.lower():
                    dl_url = link
                    break
            if dl_url:
                break
    chosen = dl_url or fallback_url
    if not chosen:
        raise RuntimeError(f"No hay enlace ZIP disponible para '{asset_id}' ({formato}).")

    sub = "modelos" if "3d" in dtype or "model" in dtype else ("hdris" if "hdri" in dtype else "texturas")
    dest_dir = ASSETS_DIR / sub / f"acg_{asset_id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / f"{asset_id}.zip"
    _download(chosen, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            if not (dest_dir / member).resolve().is_relative_to(dest_dir.resolve()):
                raise ValueError(f"Entrada ZIP insegura: {member}")
        zf.extractall(dest_dir)
    zip_path.unlink(missing_ok=True)
    meta = {
        "id": asset_id,
        "fuente": "ambientCG",
        "licencia": "CC0 1.0",
        "url": item.get("shortLink") or f"https://ambientcg.com/view?id={asset_id}",
        "formato": formato,
    }
    (dest_dir / "origen.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _reindexar_catalogo_si_local(dest_dir)
    return dest_dir


def _reindexar_catalogo_si_local(dest_dir: Path) -> None:
    """Actualiza recursos/assets_3d/catalogo_assets.json tras descargar un asset real."""
    try:
        base_real = (ROOT / "recursos" / "assets_3d").resolve()
        if not dest_dir.resolve().is_relative_to(base_real):
            return
        if str(ROOT / "herramientas") not in sys.path:
            sys.path.insert(0, str(ROOT / "herramientas"))
        import blender_assets_loader as bal

        bal.indexar_catalogo(guardar=True)
    except Exception:
        pass


def descargar_sketchfab(uid: str, nombre_carpeta: str | None = None) -> Path:
    """Descarga un modelo Sketchfab GLTF/GLB usando SKETCHFAB_TOKEN (gratis con cuenta Sketchfab)."""
    token = os.environ.get("SKETCHFAB_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Define la variable de entorno SKETCHFAB_TOKEN (gratuita en sketchfab.com/settings/password) "
            f"o descarga manualmente desde https://sketchfab.com/3d-models/{uid}"
        )
    hdr = {"Authorization": f"Token {token}"}
    info = _get_json(f"https://api.sketchfab.com/v3/models/{uid}/download", extra_headers=hdr)
    dl = (info.get("glb") or info.get("gltf") or {}).get("url")
    if not dl:
        raise RuntimeError(f"El modelo {uid} no ofrece descarga glb/gltf vía API.")
    ext = ".glb" if info.get("glb") else ".zip"
    slug = nombre_carpeta or f"sf_{uid[:10]}"
    dest_dir = ASSETS_DIR / "modelos" / slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"{slug}{ext}"
    _download(dl, out)
    if ext == ".zip":
        with zipfile.ZipFile(out) as zf:
            for member in zf.namelist():
                if not (dest_dir / member).resolve().is_relative_to(dest_dir.resolve()):
                    raise ValueError(f"Entrada ZIP insegura: {member}")
            zf.extractall(dest_dir)
        out.unlink(missing_ok=True)
    _reindexar_catalogo_si_local(dest_dir)
    return dest_dir


def main() -> int:
    ap = argparse.ArgumentParser(description="Buscador/descargador unificado 3D CC0/CC-BY para Blender 5.3.")
    ap.add_argument("--buscar", help="Término de búsqueda en inglés (ej. 'ancient stone arch')")
    ap.add_argument("--fuente", choices=("todas", "polyhaven", "ambientcg", "sketchfab"), default="todas")
    ap.add_argument("--tipo", default="all", help="Poly Haven: all|models|textures|hdris · ambientCG: Material|3DModel")
    ap.add_argument("--solo-cc0", action="store_true", help="Restringir Sketchfab únicamente a CC0")
    ap.add_argument("--limite", type=int, default=6)
    ap.add_argument("--descargar-ambientcg", metavar="ID", help="Descarga un asset ambientCG por ID (ej. Bricks075A)")
    ap.add_argument("--res", default="2K-JPG", help="Resolución/formato (ambientCG: 2K-JPG / 2K-PNG; Poly Haven: 2k)")
    ap.add_argument("--descargar-polyhaven", metavar="ID", help="Descarga un asset Poly Haven (delega en descargar_polyhaven.py)")
    ap.add_argument("--descargar-sketchfab", metavar="UID", help="Descarga un modelo Sketchfab (requiere SKETCHFAB_TOKEN)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    if args.descargar_ambientcg:
        dest = descargar_ambientcg(args.descargar_ambientcg, formato=args.res)
        print(f"[OK] ambientCG descargado en: {dest}")
        return 0

    if args.descargar_polyhaven:
        sys.path.insert(0, str(ROOT / "herramientas" / "blender_addons"))
        import descargar_polyhaven as ph

        tipo = args.tipo if args.tipo in ("models", "textures", "hdris") else "models"
        res = args.res.lower().split("-")[0]
        if tipo == "hdris":
            p = ph.descargar_hdri(args.descargar_polyhaven, res=res)
        elif tipo == "textures":
            p = ph.descargar_textura(args.descargar_polyhaven, res=res)
        else:
            p = ph.descargar_modelo(args.descargar_polyhaven, res=res)
        _reindexar_catalogo_si_local(Path(p))
        print(f"[OK] Poly Haven descargado en: {p}")
        return 0

    if args.descargar_sketchfab:
        dest = descargar_sketchfab(args.descargar_sketchfab)
        print(f"[OK] Sketchfab descargado en: {dest}")
        return 0

    if not args.buscar:
        ap.print_help()
        return 1

    resultados: list[dict] = []
    if args.fuente in ("todas", "polyhaven"):
        try:
            resultados.extend(buscar_polyhaven(args.buscar, tipo=args.tipo, limite=args.limite))
        except Exception as e:
            print(f"[AVISO] Poly Haven: {e}", file=sys.stderr)
    if args.fuente in ("todas", "ambientcg"):
        try:
            acg_tipo = "" if args.tipo == "all" else args.tipo
            resultados.extend(buscar_ambientcg(args.buscar, tipo=acg_tipo, limite=args.limite))
        except Exception as e:
            print(f"[AVISO] ambientCG: {e}", file=sys.stderr)
    if args.fuente in ("todas", "sketchfab"):
        try:
            resultados.extend(buscar_sketchfab(args.buscar, solo_cc0=args.solo_cc0, limite=args.limite))
        except Exception as e:
            print(f"[AVISO] Sketchfab: {e}", file=sys.stderr)

    if args.as_json:
        print(json.dumps(resultados, ensure_ascii=False, indent=2))
    else:
        for i, r in enumerate(resultados, 1):
            extra = f" ({r['triangulos']:,} tris · {r['autor']})" if "triangulos" in r else ""
            print(f"{i}. [{r['fuente']} · {r['licencia']}] {r['nombre']} (id: {r['id']}){extra}")
            print(f"   {r['url']}")
    return 0 if resultados else 2


if __name__ == "__main__":
    sys.exit(main())
