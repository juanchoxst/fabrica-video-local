"""Descarga y cachea siluetas GeoJSON reales (país, departamento, región, ciudad)
y coordenadas verificadas desde OpenStreetMap / Nominatim para mapa_pro.mjs.

Cero inventos ni coordenadas a ojo:
  - Resuelve polígonos administrativos reales (Polygon / MultiPolygon)
  - Simplifica vértices sobrantes con Douglas-Peucker puro en Python (sin dependencias externas)
  - Guarda caché local en recursos/mapas/siluetas/<slug>.geojson para uso 100 % offline
  - También resuelve puntos verificados (--punto) para pines geo-anclados

Ejemplos:
  python herramientas/buscar_silueta_mapa.py --buscar "Antioquia, Colombia" --tipo departamento --color "#22D3EE"
  python herramientas/buscar_silueta_mapa.py --buscar "Colombia" --tipo pais --color "#F59E0B"
  python herramientas/buscar_silueta_mapa.py --buscar "Medellin, Antioquia, Colombia" --tipo ciudad --color "#FB7185"
  python herramientas/buscar_silueta_mapa.py --punto "Medellin, Antioquia, Colombia"
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "recursos" / "mapas" / "siluetas"
USER_AGENT = "FabricaVideoEstudio/2.0 (cartografia-documental-local)"


def slugify(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", norm.lower()).strip("_")
    return slug[:72] or "silueta"


def _dist_punto_segmento(p: list[float], a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0.0 and dy == 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def simplificar_dp(puntos: list[list[float]], tol: float) -> list[list[float]]:
    if tol <= 0 or len(puntos) <= 4:
        return puntos
    # Versión iterativa para evitar límite de recursión en polígonos costeros enormes
    keep = [False] * len(puntos)
    keep[0] = keep[-1] = True
    stack = [(0, len(puntos) - 1)]
    while stack:
        i0, i1 = stack.pop()
        max_d = -1.0
        idx = -1
        a, b = puntos[i0], puntos[i1]
        for i in range(i0 + 1, i1):
            d = _dist_punto_segmento(puntos[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > tol and idx != -1:
            keep[idx] = True
            stack.append((i0, idx))
            stack.append((idx, i1))
    out = [p for p, k in zip(puntos, keep) if k]
    return out if len(out) >= 4 else puntos


def _bbox_geometria(geom: dict[str, Any]) -> list[float]:
    mnx = mny = 1e9
    mxx = mxy = -1e9
    gtype = geom.get("type")
    polys = [geom["coordinates"]] if gtype == "Polygon" else geom.get("coordinates", [])
    for poly in polys:
        for ring in poly:
            for pt in ring:
                x, y = float(pt[0]), float(pt[1])
                if x < mnx:
                    mnx = x
                if y < mny:
                    mny = y
                if x > mxx:
                    mxx = x
                if y > mxy:
                    mxy = y
    return [round(mnx, 5), round(mny, 5), round(mxx, 5), round(mxy, 5)]


def _contar_vertices(geom: dict[str, Any]) -> int:
    gtype = geom.get("type")
    polys = [geom["coordinates"]] if gtype == "Polygon" else geom.get("coordinates", [])
    return sum(len(ring) for poly in polys for ring in poly)


def simplificar_geometria(geom: dict[str, Any], tol: float) -> dict[str, Any]:
    if tol <= 0:
        return geom

    def clean_ring(ring: list[list[float]]) -> list[list[float]]:
        if len(ring) <= 6:
            return [[round(float(c[0]), 5), round(float(c[1]), 5)] for c in ring]
        cerrado = ring[0] == ring[-1]
        base = ring[:-1] if cerrado else ring
        simp = simplificar_dp(base, tol)
        simp = [[round(float(c[0]), 5), round(float(c[1]), 5)] for c in simp]
        if cerrado and simp and simp[0] != simp[-1]:
            simp.append(simp[0])
        return simp if len(simp) >= 4 else [[round(float(c[0]), 5), round(float(c[1]), 5)] for c in ring]

    gtype = geom.get("type")
    if gtype == "Polygon":
        return {"type": "Polygon", "coordinates": [clean_ring(r) for r in geom["coordinates"]]}
    if gtype == "MultiPolygon":
        return {
            "type": "MultiPolygon",
            "coordinates": [[clean_ring(r) for r in poly] for poly in geom["coordinates"]],
        }
    return geom


def _anillo_mas_grande_centroide(geom: dict[str, Any]) -> list[float]:
    gtype = geom.get("type")
    polys = [geom["coordinates"]] if gtype == "Polygon" else geom.get("coordinates", [])
    mejor = max((poly[0] for poly in polys if poly and poly[0]), key=len, default=[])
    if not mejor:
        return [0.0, 0.0]
    sx = sum(float(c[0]) for c in mejor)
    sy = sum(float(c[1]) for c in mejor)
    return [round(sx / len(mejor), 5), round(sy / len(mejor), 5)]


def _http_json(url: str, timeout: int = 25) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "es,en"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _puntaje_candidato(item: dict[str, Any], tipo: str) -> float:
    geom = item.get("geometry") or {}
    gtype = geom.get("type", "")
    props = item.get("properties") or {}
    if gtype not in ("Polygon", "MultiPolygon"):
        return -100.0
    score = 10.0 + float(props.get("importance") or 0.0) * 5.0
    if props.get("category") == "boundary" or props.get("type") == "administrative":
        score += 8.0
    addresstype = str(props.get("addresstype") or props.get("type") or "").lower()
    if tipo == "pais" and addresstype in ("country", "nation"):
        score += 12.0
    elif tipo in ("departamento", "estado", "region") and addresstype in (
        "state",
        "province",
        "region",
        "department",
        "county",
        "state_district",
    ):
        score += 12.0
    elif tipo == "ciudad" and addresstype in ("city", "town", "municipality", "village", "suburb"):
        score += 12.0
    return score


def buscar_silueta(
    consulta: str,
    *,
    tipo: str = "auto",
    color: str = "#22D3EE",
    tolerancia: float | None = None,
    salida: Path | None = None,
    forzar: bool = False,
) -> dict[str, Any]:
    """Busca y guarda una silueta GeoJSON administrativa real (con caché local)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    destino = salida or (CACHE_DIR / f"{slugify(consulta)}.geojson")
    if destino.is_file() and not forzar:
        cached = json.loads(destino.read_text(encoding="utf-8"))
        feat = (cached.get("features") or [{}])[0]
        props = feat.get("properties") or {}
        return {
            "ok": True,
            "cache": True,
            "archivo": str(destino),
            "nombre": props.get("nombre") or consulta,
            "display_name": props.get("display_name") or consulta,
            "centro": props.get("centro"),
            "bbox": props.get("bbox"),
            "vertices": _contar_vertices(feat.get("geometry") or {}),
        }

    consultas = [consulta]
    sin_prefijo = re.sub(
        r"^(departamento|estado|provincia|regi[oó]n|municipio|ciudad)\s+(de\s+la\s+|del\s+|de\s+)",
        "",
        consulta.strip(),
        flags=re.I,
    )
    if sin_prefijo and sin_prefijo != consulta.strip():
        consultas.append(sin_prefijo)

    poligonos: list[dict[str, Any]] = []
    for q_try in consultas:
        qs = urllib.parse.urlencode(
            {
                "q": q_try,
                "format": "geojson",
                "polygon_geojson": "1",
                "limit": "8",
                "addressdetails": "1",
            }
        )
        data = _http_json(f"https://nominatim.openstreetmap.org/search?{qs}")
        feats = data.get("features") or []
        poligonos = [f for f in feats if (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon")]
        if poligonos:
            break
    if not poligonos:
        raise RuntimeError(
            f"No se encontró polígono administrativo real para '{consulta}'. "
            "Prueba con '<Nombre>, <País>' (ej. 'Amazonas, Colombia')."
        )
    elegido = max(poligonos, key=lambda f: _puntaje_candidato(f, tipo))
    geom = elegido["geometry"]
    bbox = _bbox_geometria(geom)
    span = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
    if tolerancia is None:
        # Auto-tolerancia proporcional al tamaño geográfico para mantener bordes nítidos y ligeros
        tolerancia = round(max(0.0005, min(0.035, span / 900.0)), 5)
    verts_antes = _contar_vertices(geom)
    geom_simp = simplificar_geometria(geom, tolerancia)
    verts_despues = _contar_vertices(geom_simp)
    centro = _anillo_mas_grande_centroide(geom_simp)
    props_raw = elegido.get("properties") or {}

    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "nombre": consulta.split(",")[0].strip(),
                    "consulta": consulta,
                    "display_name": props_raw.get("display_name") or consulta,
                    "tipo_osm": props_raw.get("addresstype") or props_raw.get("type") or tipo,
                    "osm_id": props_raw.get("osm_id"),
                    "neon_color": color,
                    "centro": centro,
                    "bbox": bbox,
                    "fuente": "OpenStreetMap / Nominatim (ODbL)",
                },
                "geometry": geom_simp,
            }
        ],
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "cache": False,
        "archivo": str(destino),
        "nombre": fc["features"][0]["properties"]["nombre"],
        "display_name": fc["features"][0]["properties"]["display_name"],
        "centro": centro,
        "bbox": bbox,
        "vertices_antes": verts_antes,
        "vertices": verts_despues,
        "tolerancia": tolerancia,
    }


def buscar_punto(consulta: str) -> dict[str, Any]:
    """Resuelve coordenadas verificadas (lng, lat) exactas para un pin de mapa."""
    qs = urllib.parse.urlencode({"q": consulta, "format": "jsonv2", "limit": "5"})
    res = _http_json(f"https://nominatim.openstreetmap.org/search?{qs}")
    if not res:
        raise RuntimeError(f"No se encontró coordenada verificada para '{consulta}'.")
    top = res[0]
    return {
        "ok": True,
        "consulta": consulta,
        "nombre": top.get("name") or consulta.split(",")[0].strip(),
        "display_name": top.get("display_name"),
        "lng": round(float(top["lon"]), 6),
        "lat": round(float(top["lat"]), 6),
        "tipo": top.get("addresstype") or top.get("type"),
        "fuente": "OpenStreetMap / Nominatim",
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Busca y cachea siluetas GeoJSON reales y coordenadas exactas (OSM/Nominatim)."
    )
    ap.add_argument("--buscar", help="Lugar a descargar como silueta GeoJSON (ej. 'Amazonas, Colombia')")
    ap.add_argument("--punto", help="Lugar a resolver como coordenada exacta lng,lat para un pin")
    ap.add_argument(
        "--tipo",
        default="auto",
        choices=["auto", "pais", "departamento", "estado", "region", "ciudad"],
        help="Nivel geográfico esperado para priorizar el polígono correcto",
    )
    ap.add_argument("--color", default="#22D3EE", help="Color neón sugerido en HEX (#RRGGBB)")
    ap.add_argument("--simplificar", type=float, default=None, help="Tolerancia Douglas-Peucker en grados (auto si se omite)")
    ap.add_argument("--salida", type=Path, default=None, help="Ruta destino .geojson")
    ap.add_argument("--forzar", action="store_true", help="Re-descargar ignorando caché local")
    args = ap.parse_args()

    if not args.buscar and not args.punto:
        ap.error("Indica --buscar <lugar> o --punto <lugar>.")

    if args.buscar:
        res = buscar_silueta(
            args.buscar,
            tipo=args.tipo,
            color=args.color,
            tolerancia=args.simplificar,
            salida=args.salida,
            forzar=args.forzar,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    res = buscar_punto(args.punto)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
