"""Indexa los recursos propios disponibles en recursos/assets_3d."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "recursos" / "assets_3d"
CATALOG_PATH = ASSETS_DIR / "catalogo_assets.json"


def indexar_catalogo(guardar: bool = True) -> dict:
    """Escanea recursos/assets_3d/ y construye catalogo_assets.json."""
    estudios = {}
    estudios_dir = ASSETS_DIR / "estudios_blend"
    if estudios_dir.exists():
        for f in sorted(estudios_dir.glob("*.blend")):
            estudios[f.stem] = str(f.relative_to(ROOT).as_posix())

    hdris = {}
    hdris_dir = ASSETS_DIR / "hdris"
    if hdris_dir.exists():
        for ext in ("*.exr", "*.hdr"):
            for f in sorted(hdris_dir.glob(ext)):
                hdris[f.stem] = str(f.relative_to(ROOT).as_posix())

    modelos = {}
    modelos_dir = ASSETS_DIR / "modelos"
    if modelos_dir.exists():
        for d in sorted(p for p in modelos_dir.iterdir() if p.is_dir()):
            gltf = next(iter(sorted(d.glob("*.gltf"))), None) or next(iter(sorted(d.glob("*.glb"))), None)
            if gltf:
                modelos[d.name] = {
                    "archivo": str(gltf.relative_to(ROOT).as_posix()),
                    "formato": gltf.suffix.lower().lstrip("."),
                }

    texturas = {}
    texturas_dir = ASSETS_DIR / "texturas"
    if texturas_dir.exists():
        for d in sorted(p for p in texturas_dir.iterdir() if p.is_dir()):
            imgs = sorted(list(d.glob("*.jpg")) + list(d.glob("*.png")) + list(d.glob("*.exr")))
            if not imgs:
                continue
            maps: dict[str, str] = {}
            for img in imgs:
                low = img.name.lower()
                rel = str(img.relative_to(ROOT).as_posix())
                if (
                    "diffuse" in low
                    or "_diff_" in low
                    or "_col_" in low
                    or "_color." in low
                    or "_color_" in low
                    or "albedo" in low
                ):
                    maps["diffuse"] = rel
                elif "normaldx" in low or "_nor_dx" in low:
                    continue
                elif "nor_gl" in low or "normalgl" in low or "_normal" in low or "_nor_" in low:
                    if "normal" not in maps or "gl" in low:
                        maps["normal"] = rel
                elif "_rough_" in low or "roughness" in low:
                    maps["roughness"] = rel
                elif "_arm_" in low:
                    maps["arm"] = rel
                elif "_disp_" in low or "displacement" in low:
                    maps["displacement"] = rel
            if maps:
                texturas[d.name] = maps

    data = {
        "resumen": {
            "estudios_blend": len(estudios),
            "hdris": len(hdris),
            "modelos_gltf": len(modelos),
            "texturas_pbr": len(texturas),
        },
        "estudios_blend": estudios,
        "hdris": hdris,
        "modelos": modelos,
        "texturas": texturas,
    }
    if guardar:
        CATALOG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def cargar_catalogo() -> dict:
    if not CATALOG_PATH.exists():
        return indexar_catalogo(guardar=True)
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def buscar_assets(query: str, tipo: str | None = None) -> dict:
    cat = cargar_catalogo()
    q = query.strip().lower()
    grupos = [tipo] if tipo else ["estudios_blend", "hdris", "modelos", "texturas"]
    out = {}
    for g in grupos:
        hits = [k for k in cat.get(g, {}).keys() if q in k.lower()]
        if hits:
            out[g] = hits
    return out


# ---------------------------------------------------------------------------
# Helpers de Blender 5.3 (solo requieren `bpy` cuando se ejecutan en Blender)
# ---------------------------------------------------------------------------
def _require_bpy():
    import bpy  # type: ignore
    return bpy


def _resolve_asset(cat_section: dict, nombre: str, etiqueta: str):
    if nombre in cat_section:
        return cat_section[nombre]
    # Búsqueda tolerante (prefijo o substring)
    low = nombre.lower()
    for k, v in cat_section.items():
        if k.lower() == low or low in k.lower():
            return v
    raise KeyError(
        f"No se encontró {etiqueta} '{nombre}' en catalogo_assets.json. "
        f"Disponibles ({len(cat_section)}): {', '.join(list(cat_section.keys())[:12])}..."
    )


def abrir_estudio(nombre: str = "biblico_calido", limpiar_objetos: bool = False):
    """Abre uno de los 3 estudios .blend calibrados (biblico_calido, diorama_diurno, estudio_lujo_luminoso)."""
    bpy = _require_bpy()
    cat = cargar_catalogo()
    rel = _resolve_asset(cat["estudios_blend"], nombre, "estudio .blend")
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / rel))
    if limpiar_objetos:
        for obj in list(bpy.data.objects):
            if obj.type == "MESH":
                bpy.data.objects.remove(obj, do_unlink=True)
    return bpy.context.scene


def cargar_hdri(nombre: str, strength: float = 1.0, rotacion_z_deg: float = 0.0):
    """Carga un HDRI 2K (.exr) real de recursos/assets_3d/hdris/ en el World actual."""
    bpy = _require_bpy()
    cat = cargar_catalogo()
    rel = _resolve_asset(cat["hdris"], nombre, "HDRI")
    hdri_path = str((ROOT / rel).resolve())

    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("WorldHDRI")
    world = scene.world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = float(strength)

    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdri_path, check_existing=True)

    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rotacion_z_deg))

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")

    nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def cargar_cielo_fisico(
    elevacion_deg: float = 14.0,
    rotacion_deg: float = 35.0,
    strength: float = 0.95,
    aerosol: float = 1.5,
):
    """Configura cielo físico de Blender 5.3 usando MULTIPLE_SCATTERING (nunca NISHITA)."""
    bpy = _require_bpy()
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("CieloFisico")
    world = scene.world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = float(strength)

    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_elevation = math.radians(elevacion_deg)
    sky.sun_rotation = math.radians(rotacion_deg)
    if hasattr(sky, "aerosol_density"):
        sky.aerosol_density = float(aerosol)

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    return world


def material_pbr(
    nombre_textura: str,
    escala_uv: float = 2.0,
    fuerza_normal: float = 1.0,
    box_projection: bool = True,
    tinte: tuple[float, float, float] | None = None,
):
    """Crea un material Principled BSDF 2K real (Diffuse + Normal + Roughness/ARM) desde Poly Haven."""
    bpy = _require_bpy()
    cat = cargar_catalogo()
    maps = _resolve_asset(cat["texturas"], nombre_textura, "textura PBR")

    mat_name = f"PBR_{nombre_textura}_{escala_uv:.1f}"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]

    mat = bpy.data.materials.new(mat_name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (escala_uv, escala_uv, escala_uv)
    coord_socket = tex_coord.outputs["Object"] if box_projection else tex_coord.outputs["UV"]
    nt.links.new(coord_socket, mapping.inputs["Vector"])

    def _load_tex(rel_path: str, colorspace: str):
        node = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str((ROOT / rel_path).resolve()), check_existing=True)
        try:
            img.colorspace_settings.name = colorspace
        except Exception:
            pass
        node.image = img
        if box_projection:
            node.projection = "BOX"
            node.projection_blend = 0.25
        nt.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node

    if "diffuse" in maps:
        diff_node = _load_tex(maps["diffuse"], "sRGB")
        if tinte is not None:
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 0.35
            mix.inputs["B"].default_value = (tinte[0], tinte[1], tinte[2], 1.0)
            nt.links.new(diff_node.outputs["Color"], mix.inputs["A"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(diff_node.outputs["Color"], bsdf.inputs["Base Color"])

    if "roughness" in maps:
        rough_node = _load_tex(maps["roughness"], "Non-Color")
        nt.links.new(rough_node.outputs["Color"], bsdf.inputs["Roughness"])
    elif "arm" in maps:
        arm_node = _load_tex(maps["arm"], "Non-Color")
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(arm_node.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    if "normal" in maps:
        nor_node = _load_tex(maps["normal"], "Non-Color")
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = float(fuerza_normal)
        nt.links.new(nor_node.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def importar_modelo(
    nombre_modelo: str,
    ubicacion=(0.0, 0.0, 0.0),
    rotacion_deg=(0.0, 0.0, 0.0),
    escala=1.0,
    nombre_instancia: str | None = None,
):
    """
    Importa un modelo GLTF real de recursos/assets_3d/modelos/ y devuelve un Empty padre
    que controla ubicación, rotación y escala de toda la jerarquía importada.
    """
    bpy = _require_bpy()
    cat = cargar_catalogo()
    info = _resolve_asset(cat["modelos"], nombre_modelo, "modelo GLTF")
    gltf_path = str((ROOT / info["archivo"]).resolve())

    antes = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=gltf_path)
    nuevos = [obj for obj in bpy.data.objects if obj not in antes]
    raices = [obj for obj in nuevos if obj.parent is None]

    parent = bpy.data.objects.new(nombre_instancia or f"Asset_{nombre_modelo}", None)
    bpy.context.collection.objects.link(parent)
    for r in raices:
        r.parent = parent

    parent.location = tuple(ubicacion)
    parent.rotation_euler = tuple(math.radians(a) for a in rotacion_deg)
    if isinstance(escala, (int, float)):
        parent.scale = (float(escala), float(escala), float(escala))
    else:
        parent.scale = tuple(escala)

    for obj in nuevos:
        if obj.type == "MESH" and obj.data:
            for poly in obj.data.polygons:
                poly.use_smooth = True

    return parent


def agregar_suelo_pbr(
    nombre_textura: str = "stony_dirt_path",
    tamano: float = 40.0,
    escala_uv: float = 8.0,
    subdiv: int = 32,
    relieve: float = 0.22,
    ubicacion=(0.0, 0.0, 0.0),
):
    """Crea terreno orgánico subdividido con relieve real y material PBR 2K (nunca un plano liso)."""
    bpy = _require_bpy()
    bpy.ops.mesh.primitive_grid_add(
        x_subdivisions=subdiv,
        y_subdivisions=subdiv,
        size=tamano,
        location=ubicacion,
    )
    suelo = bpy.context.active_object
    suelo.name = f"Terreno_{nombre_textura}"
    for v in suelo.data.vertices:
        wx, wy = v.co.x, v.co.y
        # Mantener sendero central suavemente transitable y dar relieve orgánico a los lados
        dist_camino = abs(wx)
        factor = min(1.0, max(0.15, (dist_camino - 1.5) / 5.0))
        v.co.z += (math.sin(wx * 0.45) * math.cos(wy * 0.38) + 0.5 * math.sin(wx * 0.9 + wy * 0.7)) * relieve * factor
    for poly in suelo.data.polygons:
        poly.use_smooth = True

    mat = material_pbr(nombre_textura, escala_uv=escala_uv, fuerza_normal=1.2, box_projection=False)
    suelo.data.materials.append(mat)
    return suelo


def renderizar_fotograma_hero(
    scene,
    salida_png: str,
    frame: int = 1,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """
    Renderiza 1 fotograma fijo en PNG a calidad final para el STOP GATE #2 (Puerta del Fotograma Hero).
    Permite inspeccionar luz, materiales PBR y encuadre en segundos antes de renderizar 1.700 frames.
    """
    out_path = Path(salida_png).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prev_path = scene.render.filepath
    prev_fmt = scene.render.image_settings.file_format
    prev_media = getattr(scene.render.image_settings, "media_type", None)

    scene.frame_set(int(frame))
    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = 100
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out_path)

    _require_bpy().ops.render.render(write_still=True)

    # Restaurar configuración previa
    scene.render.filepath = prev_path
    if prev_media is not None and hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = prev_media
    scene.render.image_settings.file_format = prev_fmt
    return out_path


def main():
    parser = argparse.ArgumentParser(description="Indexa y consulta la biblioteca PBR 3D del estudio.")
    parser.add_argument("--indexar", action="store_true", help="Reconstruye recursos/assets_3d/catalogo_assets.json")
    parser.add_argument("--buscar", type=str, default="", help="Busca assets por palabra clave")
    parser.add_argument("--tipo", choices=["estudios_blend", "hdris", "modelos", "texturas"], default=None)
    args = parser.parse_args()

    if args.indexar or not CATALOG_PATH.exists():
        cat = indexar_catalogo(guardar=True)
        print(f"OK: Catálogo actualizado en {CATALOG_PATH}")
        print(json.dumps(cat["resumen"], indent=2, ensure_ascii=False))

    if args.buscar:
        res = buscar_assets(args.buscar, args.tipo)
        print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
