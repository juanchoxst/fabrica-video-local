"""Constructor de Escenas 2.5D Cinematográficas Multi-Plano para Blender 5.3 (Estilo #2).

Resuelve el 2.5D real separándolo de las fotos planas en CSS y de los objetos 3D vacíos:
- 5 a 7 capas físicas reales en profundidad Y dentro del espacio 3D de Blender.
- Suelo PBR físico receptor de sombras de contacto proyectadas por cada recorte 2D.
- Partículas de polvo/atmósfera en 3D delante del lente + Mist Pass.
- Cámara cinematográfica con DOF real (f/2.0–2.6) y rango de movimiento seguro anti-"caja de zapatos".
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

CAPAS_25D_DEFECTO: dict[str, float] = {
    "primer_plano_bokeh": -1.45,
    "suelo_protagonistas": 0.0,
    "plano_secundario": 2.2,
    "plano_medio": 5.8,
    "horizonte": 11.5,
    "fondo_cielo": 17.5,
}


def _require_bpy():
    import bpy  # type: ignore
    return bpy


def construir_escenario_25d(
    scene,
    textura_suelo: str = "stony_dirt_path",
    preset_entorno: str = "hora_dorada_epica",
    tamano_suelo: float = 42.0,
    escala_uv: float = 10.0,
    lente: str = "humano_50",
    fstop: float = 2.2,
    pos_cam: tuple[float, float, float] = (0.0, -4.6, 1.38),
    pos_target: tuple[float, float, float] = (0.0, 0.2, 1.15),
) -> dict[str, Any]:
    """Inicializa una escena 2.5D Multi-Plano con suelo PBR receptor, atmósfera y cámara DOF."""
    bpy = _require_bpy()
    from blender_assets_loader import material_pbr
    from blender_camara_cine import configurar_limite_vram_8gb, crear_rig_camara_cine
    from blender_entornos_cine import agregar_luz_tres_puntos, configurar_entorno

    for obj in list(bpy.data.objects):
        if obj.type in ("MESH", "LIGHT", "CAMERA", "EMPTY", "CURVE", "FONT"):
            bpy.data.objects.remove(obj, do_unlink=True)
    scene.camera = None

    configurar_limite_vram_8gb(scene, max_tex=2048)
    configurar_entorno(scene, preset=preset_entorno)

    # Suelo 3D PBR físico con pendiente trasera muy suave para recibir sombras de contacto reales
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=48, y_subdivisions=48, size=tamano_suelo, location=(0.0, 7.0, 0.0))
    suelo = bpy.context.active_object
    suelo.name = "Suelo25D_PBR"
    for v in suelo.data.vertices:
        wy = v.co.y + 7.0
        if wy > 3.2:
            v.co.z += (wy - 3.2) * 0.045 + 0.08 * math.sin(v.co.x * 0.32)
        else:
            v.co.z += 0.015 * math.sin(v.co.x * 0.8) * math.cos(wy * 0.7)
    for p in suelo.data.polygons:
        p.use_smooth = True
    suelo.data.materials.append(material_pbr(textura_suelo, escala_uv=escala_uv, fuerza_normal=1.1, box_projection=False))

    luces = agregar_luz_tres_puntos(target=pos_target, preset=preset_entorno)
    rig = crear_rig_camara_cine(
        scene,
        nombre="Cam25D",
        pos_cam=pos_cam,
        pos_target=pos_target,
        lente=lente,
        fstop=fstop,
        handheld=0.012,
    )
    return {"suelo": suelo, "luces": luces, "rig": rig}


def agregar_capa_25d(
    nombre: str,
    ruta_imagen: str | Path,
    profundidad_y: float = 0.0,
    altura: float = 1.85,
    x: float = 0.0,
    z: float = 0.0,
    rot_z_deg: float = 0.0,
    roughness: float = 0.88,
    emision: float = 0.0,
    proyecta_sombra: bool = True,
):
    """Inserta una placa 2D recortada (PNG alfa o pintura) en profundidad Y real dentro de 3D."""
    bpy = _require_bpy()
    img_path = Path(ruta_imagen).resolve()
    if not img_path.is_file():
        raise FileNotFoundError(f"Imagen de capa 2.5D no encontrada: {img_path}")

    img = bpy.data.images.load(str(img_path), check_existing=True)
    aspect = (img.size[0] / img.size[1]) if (img.size[0] and img.size[1]) else 0.75
    ancho = altura * aspect

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(x, profundidad_y, z + altura * 0.5))
    plano = bpy.context.active_object
    plano.name = nombre
    plano.scale = (ancho, altura, 1.0)
    plano.rotation_euler = (math.radians(90.0), 0.0, math.radians(rot_z_deg))
    if not proyecta_sombra and hasattr(plano, "visible_shadow"):
        plano.visible_shadow = False

    mat = bpy.data.materials.new(name=f"MatCapa25D_{nombre}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = float(roughness)
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.05

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    if emision > 0.0 and "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = float(emision)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    plano.data.materials.append(mat)
    return plano


def agregar_particulas_atmosfera_25d(
    cantidad: int = 36,
    rango_x: tuple[float, float] = (-2.6, 2.6),
    rango_y: tuple[float, float] = (-2.0, 4.5),
    rango_z: tuple[float, float] = (0.35, 3.1),
    color: tuple[float, float, float] = (1.0, 0.87, 0.58),
    f_ini: int = 1,
    f_fin: int = 120,
) -> list[Any]:
    """Crea motas luminosas de polvo flotando en 3D con bokeh para realzar la profundidad 2.5D."""
    bpy = _require_bpy()
    mat = bpy.data.materials.new("Mat_Polvo25D")
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*color, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 3.2

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.014, location=(0.0, 0.0, -5.0))
    base_mesh = bpy.context.active_object.data
    bpy.data.objects.remove(bpy.context.active_object, do_unlink=True)
    base_mesh.materials.append(mat)

    motas = []
    for i in range(int(cantidad)):
        # Distribución determinista (sin depender de estado global random)
        u = ((i * 0.6180339887) % 1.0)
        v = ((i * 0.3819660113 + 0.27) % 1.0)
        w = ((i * 0.7548776662 + 0.13) % 1.0)
        px = rango_x[0] + (rango_x[1] - rango_x[0]) * u
        py = rango_y[0] + (rango_y[1] - rango_y[0]) * v
        pz = rango_z[0] + (rango_z[1] - rango_z[0]) * w
        ob = bpy.data.objects.new(f"Polvo25D_{i:02d}", base_mesh)
        escala = 0.65 + (i % 4) * 0.35
        ob.scale = (escala, escala, escala)
        ob.location = (px, py, pz)
        bpy.context.collection.objects.link(ob)

        ob.keyframe_insert(data_path="location", frame=int(f_ini))
        ob.location = (px + 0.26 * (1 if i % 2 == 0 else -1), py - 0.12, pz + 0.18)
        ob.keyframe_insert(data_path="location", frame=int(f_fin))
        motas.append(ob)
    return motas


def animar_camara_25d_segura(
    rig: dict[str, Any],
    modo: str = "dolly_in",
    amplitud: float = 0.65,
    f_ini: int = 1,
    f_fin: int = 120,
):
    """Mueve la cámara dentro de un cono seguro anti-'caja de zapatos' preservando el paralaje."""
    from blender_camara_cine import animar_dolly_curva

    x0, y0, z0 = tuple(rig["cam"].location)
    m = (modo or "dolly_in").strip().lower()
    if m == "pan_der":
        pts = [(x0 - amplitud * 0.7, y0, z0), (x0, y0 + amplitud * 0.25, z0 + 0.04), (x0 + amplitud * 0.7, y0 + amplitud * 0.4, z0 + 0.08)]
    elif m == "pan_izq":
        pts = [(x0 + amplitud * 0.7, y0, z0), (x0, y0 + amplitud * 0.25, z0 + 0.04), (x0 - amplitud * 0.7, y0 + amplitud * 0.4, z0 + 0.08)]
    elif m == "dolly_out":
        pts = [(x0 - amplitud * 0.25, y0 + amplitud * 0.85, z0 - 0.05), (x0, y0 + amplitud * 0.4, z0), (x0 + amplitud * 0.25, y0, z0 + 0.08)]
    else:  # dolly_in cinematográfico con ligero arco lateral
        pts = [(x0 - amplitud * 0.35, y0, z0 + 0.06), (x0, y0 + amplitud * 0.45, z0 + 0.02), (x0 + amplitud * 0.30, y0 + amplitud * 0.95, z0 - 0.04)]
    return animar_dolly_curva(rig, pts, f_inicio=f_ini, f_fin=f_fin, interpolacion="LINEAR")
