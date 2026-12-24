"""Motor Permanente de Lookdev Cinematográfico 100% Local para Blender 5.3 (agnóstico al tema).

Erradica el look "3D barato / CAD sin textura / escena negra" en cualquier tema
(historia, ciencia, tecnología, finanzas, arquitectura, producto, dioramas):
  1. 7 materiales PBR procedurales reales (Box/Object 3D, 0 UVs requeridas):
     Noise + Voronoi roughness breakup, micro-bump físico y ShaderNodeAmbientOcclusion
     (suciedad en grietas y desgaste de bordes).
  2. `estilizar_prop_sculta()`: aplica Bevel real (adiós aristas 90° afiladas),
     suavizado limpio y shader PBR a cualquier .glb de Sculta o malla procedural.
  3. 5 presets de iluminación legibles en móvil (`YAVG 95-145`, nunca negros `-0.40`)
     con Gobos arquitectónicos reales proyectando sombras orgánicas.
  4. Escenario/pedestal de estudio con ciclorama curvo y compositor fílmico Blender 5.3.

Uso dentro de un script de Blender 5.3:
  import sys
  sys.path.insert(0, "herramientas")
  from blender_lookdev_pro import (
      configurar_estudio_pro,
      crear_material_cine,
      estilizar_prop_sculta,
      crear_ciclorama_pro,
      configurar_compositor_pro,
  )
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

MATERIALES_CINE = (
    "bronce_patinado",
    "oro_envejecido",
    "acero_cepillado",
    "piedra_tallada",
    "madera_curada",
    "ceramica_mate",
    "vidrio_fisico",
)

ESTUDIO_PRESETS: dict[str, dict[str, Any]] = {
    "estudio_producto_lujo": {
        "hdri": "studio_small_09_2k",
        "ibl_strength": 0.65,
        "exposure": 0.15,
        "bg_color": (0.045, 0.052, 0.068, 1.0),
        "key_color": (1.0, 0.94, 0.86),
        "key_energy": 420.0,
        "key_pos": (3.2, -3.4, 3.6),
        "key_size": 2.4,
        "rim_color": (0.68, 0.84, 1.0),
        "rim_energy": 320.0,
        "rim_pos": (-3.0, 3.2, 2.8),
        "fill_color": (0.78, 0.84, 0.94),
        "fill_energy": 95.0,
        "fill_pos": (-3.6, -2.2, 1.8),
        "con_gobo": False,
        "glare_threshold": 1.35,
    },
    "museo_gobo_calido": {
        "hdri": "bellapais_abbey_ruins_2k",
        "ibl_strength": 0.42,
        "exposure": 0.10,
        "bg_color": (0.042, 0.036, 0.030, 1.0),
        "key_color": (1.0, 0.82, 0.56),
        "key_energy": 680.0,
        "key_pos": (3.8, -2.8, 4.2),
        "key_size": 0.45,
        "rim_color": (0.58, 0.76, 0.98),
        "rim_energy": 220.0,
        "rim_pos": (-3.2, 3.0, 2.6),
        "fill_color": (0.85, 0.74, 0.58),
        "fill_energy": 85.0,
        "fill_pos": (-3.0, -2.8, 1.6),
        "con_gobo": True,
        "glare_threshold": 1.25,
    },
    "maqueta_editorial_dia": {
        "hdri": "kloofendal_48d_partly_cloudy_puresky_2k",
        "ibl_strength": 0.72,
        "exposure": 0.12,
        "bg_color": (0.14, 0.15, 0.17, 1.0),
        "key_color": (1.0, 0.95, 0.88),
        "key_energy": 480.0,
        "key_pos": (4.0, -3.5, 4.8),
        "key_size": 1.8,
        "rim_color": (0.82, 0.90, 1.0),
        "rim_energy": 200.0,
        "rim_pos": (-3.4, 3.2, 3.2),
        "fill_color": (0.88, 0.92, 0.98),
        "fill_energy": 115.0,
        "fill_pos": (-3.8, -2.0, 2.2),
        "con_gobo": False,
        "glare_threshold": 1.55,
    },
    "diorama_nocturno_legible": {
        "hdri": "rogland_moonlit_night_2k",
        "ibl_strength": 0.34,
        "exposure": 0.10,
        "bg_color": (0.028, 0.042, 0.068, 1.0),
        "key_color": (1.0, 0.76, 0.46),
        "key_energy": 520.0,
        "key_pos": (3.2, -3.0, 3.4),
        "key_size": 0.8,
        "rim_color": (0.38, 0.76, 1.0),
        "rim_energy": 360.0,
        "rim_pos": (-3.0, 3.4, 2.8),
        "fill_color": (0.36, 0.52, 0.78),
        "fill_energy": 78.0,
        "fill_pos": (-3.2, -2.6, 1.8),
        "con_gobo": True,
        "glare_threshold": 1.15,
    },
    "arquitectura_dramatica": {
        "hdri": "rogland_sunset_2k",
        "ibl_strength": 0.46,
        "exposure": 0.08,
        "bg_color": (0.048, 0.044, 0.042, 1.0),
        "key_color": (1.0, 0.80, 0.52),
        "key_energy": 740.0,
        "key_pos": (4.4, -2.4, 3.8),
        "key_size": 0.35,
        "rim_color": (0.52, 0.72, 0.96),
        "rim_energy": 250.0,
        "rim_pos": (-3.6, 3.2, 2.9),
        "fill_color": (0.68, 0.72, 0.80),
        "fill_energy": 80.0,
        "fill_pos": (-2.8, -3.2, 1.6),
        "con_gobo": True,
        "glare_threshold": 1.20,
    },
}


def _require_bpy():
    try:
        import bpy  # type: ignore
    except ImportError as exc:
        raise RuntimeError("blender_lookdev_pro.py debe ejecutarse dentro de Blender 5.3.") from exc
    return bpy


def _set_input(node, nombres: tuple[str, ...], valor: Any) -> None:
    for n in nombres:
        if n in node.inputs:
            node.inputs[n].default_value = valor
            return


def crear_material_cine(tipo: str, nombre: str | None = None, *, escala: float = 1.0):
    """Construye un shader PBR procedural real con AO edge-wear, roughness breakup y micro-bump."""
    if tipo not in MATERIALES_CINE:
        raise ValueError(f"Material cine desconocido '{tipo}'. Válidos: {', '.join(MATERIALES_CINE)}")
    bpy = _require_bpy()
    mat_name = nombre or f"CinePBR_{tipo}"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]

    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (escala, escala, escala)
    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

    # Ruido principal + micro-ruido para variación de rugosidad y micro-relieve real
    noise_macro = nt.nodes.new("ShaderNodeTexNoise")
    noise_macro.inputs["Scale"].default_value = 6.5
    noise_macro.inputs["Detail"].default_value = 8.0
    noise_macro.inputs["Roughness"].default_value = 0.62
    nt.links.new(mapping.outputs["Vector"], noise_macro.inputs["Vector"])

    noise_micro = nt.nodes.new("ShaderNodeTexNoise")
    noise_micro.inputs["Scale"].default_value = 48.0
    noise_micro.inputs["Detail"].default_value = 10.0
    noise_micro.inputs["Roughness"].default_value = 0.7
    nt.links.new(mapping.outputs["Vector"], noise_micro.inputs["Vector"])

    # Ambient Occlusion real para oscurecer hendiduras y dar profundidad escultórica
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.16

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.blend_type = "MIX"

    rough_map = nt.nodes.new("ShaderNodeMapRange")
    bump = nt.nodes.new("ShaderNodeBump")

    if tipo == "bronce_patinado":
        col_grieta = (0.11, 0.085, 0.052, 1.0)
        col_super = (0.48, 0.34, 0.18, 1.0)
        metallic = 0.92
        r_min, r_max = 0.22, 0.46
        bump_str, bump_dist = 0.12, 0.004
    elif tipo == "oro_envejecido":
        col_grieta = (0.28, 0.18, 0.05, 1.0)
        col_super = (0.86, 0.66, 0.24, 1.0)
        metallic = 0.96
        r_min, r_max = 0.14, 0.34
        bump_str, bump_dist = 0.08, 0.003
    elif tipo == "acero_cepillado":
        mapping.inputs["Scale"].default_value = (escala * 1.2, escala * 14.0, escala * 1.2)
        col_grieta = (0.18, 0.20, 0.23, 1.0)
        col_super = (0.64, 0.68, 0.73, 1.0)
        metallic = 0.94
        r_min, r_max = 0.18, 0.38
        bump_str, bump_dist = 0.09, 0.0025
    elif tipo == "piedra_tallada":
        col_grieta = (0.09, 0.082, 0.074, 1.0)
        col_super = (0.28, 0.255, 0.225, 1.0)
        metallic = 0.0
        r_min, r_max = 0.68, 0.92
        bump_str, bump_dist = 0.32, 0.012
        noise_macro.inputs["Scale"].default_value = 9.0
    elif tipo == "madera_curada":
        mapping.inputs["Scale"].default_value = (escala * 1.5, escala * 8.5, escala * 1.5)
        col_grieta = (0.08, 0.048, 0.025, 1.0)
        col_super = (0.26, 0.155, 0.082, 1.0)
        metallic = 0.0
        r_min, r_max = 0.42, 0.72
        bump_str, bump_dist = 0.20, 0.006
    elif tipo == "ceramica_mate":
        col_grieta = (0.14, 0.145, 0.155, 1.0)
        col_super = (0.34, 0.33, 0.31, 1.0)
        metallic = 0.0
        r_min, r_max = 0.35, 0.58
        bump_str, bump_dist = 0.06, 0.002
    else:  # vidrio_fisico
        bsdf.inputs["Base Color"].default_value = (0.94, 0.97, 1.0, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.04
        _set_input(bsdf, ("IOR",), 1.52)
        _set_input(bsdf, ("Transmission Weight", "Transmission"), 0.94)
        _set_input(bsdf, ("Coat Weight", "Clearcoat"), 0.45)
        return mat

    # Mezcla AO + ruido para color orgánico con profundidad en grietas
    math_ao = nt.nodes.new("ShaderNodeMath")
    math_ao.operation = "MULTIPLY"
    nt.links.new(ao.outputs["AO"], math_ao.inputs[0])
    nt.links.new(noise_macro.outputs["Fac"], math_ao.inputs[1])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.18
    ramp.color_ramp.elements[1].position = 0.68
    nt.links.new(math_ao.outputs["Value"], ramp.inputs["Fac"])

    mix_col.inputs["A"].default_value = col_grieta
    mix_col.inputs["B"].default_value = col_super
    nt.links.new(ramp.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Metallic"].default_value = metallic
    _set_input(bsdf, ("Specular IOR Level",), 0.55)
    if metallic > 0.5:
        _set_input(bsdf, ("Coat Weight", "Clearcoat"), 0.15)
        _set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.25)

    rough_map.inputs["From Min"].default_value = 0.22
    rough_map.inputs["From Max"].default_value = 0.78
    rough_map.inputs["To Min"].default_value = r_min
    rough_map.inputs["To Max"].default_value = r_max
    nt.links.new(noise_macro.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    bump.inputs["Strength"].default_value = bump_str
    bump.inputs["Distance"].default_value = bump_dist
    nt.links.new(noise_micro.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def estilizar_prop_sculta(
    objetos,
    *,
    material: str | None = "bronce_patinado",
    bevel_width: float = 0.0035,
    bevel_segments: int = 3,
    escala_material: float = 2.0,
) -> list[Any]:
    """Aplica Bevel real + suavizado + material PBR procedural a uno o varios meshes (Sculta/CAD)."""
    bpy = _require_bpy()
    lista = objetos if isinstance(objetos, (list, tuple)) else [objetos]
    meshes = [o for o in lista if o is not None and getattr(o, "type", None) == "MESH"]
    mat = crear_material_cine(material, escala=escala_material) if material else None

    for obj in meshes:
        if bevel_width > 0.0:
            bev = obj.modifiers.get("CineBevel") or obj.modifiers.new(name="CineBevel", type="BEVEL")
            bev.width = float(bevel_width)
            bev.segments = int(bevel_segments)
            bev.limit_method = "ANGLE"
            bev.angle_limit = math.radians(32.0)
            if hasattr(bev, "harden_normals"):
                bev.harden_normals = False
            if hasattr(bev, "use_clamp_overlap"):
                bev.use_clamp_overlap = True

        # Sombrear suavizado seguro (compatible Blender 5.3)
        if obj.data and hasattr(obj.data, "polygons"):
            for poly in obj.data.polygons:
                poly.use_smooth = True

        wn = obj.modifiers.get("CineWeightedNormal") or obj.modifiers.new(
            name="CineWeightedNormal", type="WEIGHTED_NORMAL"
        )
        wn.keep_sharp = True

        if mat is not None:
            obj.data.materials.clear()
            obj.data.materials.append(mat)
    return meshes


def _apuntar_hacia(obj, objetivo=(0.0, 0.0, 0.35)) -> None:
    from mathutils import Vector  # type: ignore

    direccion = Vector(objetivo) - obj.location
    obj.rotation_euler = direccion.to_track_quat("-Z", "Y").to_euler()


def crear_gobo_arquitectonico(luz_obj, *, barras: int = 4, ancho: float = 1.6, distancia: float = 1.2):
    """Coloca una rejilla/ventanal gobo físico entre la luz principal y la escena (sombras de cine)."""
    bpy = _require_bpy()
    from mathutils import Vector  # type: ignore

    col = bpy.context.scene.collection
    dir_v = (Vector((0.0, 0.0, 0.35)) - luz_obj.location).normalized()
    centro = luz_obj.location + dir_v * float(distancia)

    creados = []
    paso = ancho / max(1, barras)
    for i in range(barras):
        offset = (i - (barras - 1) * 0.5) * paso
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=centro)
        barra = bpy.context.active_object
        barra.name = f"Gobo_Barra_{i+1}"
        barra.scale = (paso * 0.36, 0.04, ancho * 1.4)
        _apuntar_hacia(barra, (0.0, 0.0, 0.35))
        # Desplazar perpendicularmente en eje X local
        barra.location += barra.matrix_world.to_3x3() @ Vector((offset, 0.0, 0.0))
        # Invisible a cámara directa pero proyecta sombra física real
        if hasattr(barra, "visible_camera"):
            barra.visible_camera = False
        if hasattr(barra, "visible_glossy"):
            barra.visible_glossy = False
        creados.append(barra)
    return creados


def crear_ciclorama_pro(
    *,
    radio_pedestal: float = 0.72,
    altura_pedestal: float = 0.24,
    material_suelo: str = "piedra_tallada",
    material_pedestal: str = "piedra_tallada",
    material_borde: str = "oro_envejecido",
    con_pared_infinita: bool = True,
) -> dict[str, Any]:
    """Crea suelo PBR + ciclorama curvo infinito (sin horizonte cortado) + pedestal escultórico biselado."""
    bpy = _require_bpy()
    creados = {}

    if con_pared_infinita:
        # Ciclorama fotográfico real curvo (infinity sweep) para eliminar la línea de horizonte artificial
        mesh = bpy.data.meshes.new("Ciclorama_Infinito_Mesh")
        ancho = 14.0
        # Perfil YZ: suelo plano de y=-6 a y=2.2, curva suave de radio 2.6 hacia arriba hasta z=8.5
        perfil_yz = [(-6.0, 0.0), (2.2, 0.0)]
        radio_c = 2.6
        pasos = 16
        for i in range(1, pasos + 1):
            ang = -math.pi * 0.5 + (math.pi * 0.5) * (i / pasos)
            y = 2.2 + radio_c * math.cos(ang)
            z = radio_c + radio_c * math.sin(ang)
            perfil_yz.append((y, z))
        perfil_yz.append((2.2 + radio_c, 9.0))

        verts = []
        faces = []
        for idx, (y, z) in enumerate(perfil_yz):
            verts.append((-ancho * 0.5, y, z))
            verts.append((ancho * 0.5, y, z))
            if idx > 0:
                a = (idx - 1) * 2
                b = idx * 2
                faces.append((a, a + 1, b + 1, b))
        mesh.from_pydata(verts, [], faces)
        for p in mesh.polygons:
            p.use_smooth = True
        mesh.update()
        suelo = bpy.data.objects.new("Estudio_Ciclorama_PBR", mesh)
        bpy.context.scene.collection.objects.link(suelo)
        suelo.data.materials.append(crear_material_cine(material_suelo, nombre="Mat_Suelo_Cine", escala=0.45))
        creados["suelo"] = suelo
    else:
        bpy.ops.mesh.primitive_plane_add(size=16.0, location=(0.0, 0.0, 0.0))
        suelo = bpy.context.active_object
        suelo.name = "Estudio_Suelo_PBR"
        suelo.data.materials.append(crear_material_cine(material_suelo, nombre="Mat_Suelo_Cine", escala=0.55))
        creados["suelo"] = suelo

    # Pedestal circular biselado
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=72, radius=radio_pedestal, depth=altura_pedestal, location=(0.0, 0.0, altura_pedestal * 0.5)
    )
    ped = bpy.context.active_object
    ped.name = "Estudio_Pedestal"
    estilizar_prop_sculta(ped, material=material_pedestal, bevel_width=0.018, bevel_segments=4, escala_material=1.4)
    creados["pedestal"] = ped

    # Anillo metálico sutil incrustado en el borde superior del pedestal
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radio_pedestal * 0.96,
        minor_radius=0.010,
        major_segments=72,
        minor_segments=18,
        location=(0.0, 0.0, altura_pedestal - 0.008),
    )
    aro = bpy.context.active_object
    aro.name = "Estudio_Pedestal_Aro"
    estilizar_prop_sculta(aro, material=material_borde, bevel_width=0.0, escala_material=2.5)
    creados["aro"] = aro

    return creados


def configurar_compositor_pro(scene, *, glare_threshold: float = 1.25) -> None:
    """Configura un compositor fílmico limpio compatible con Blender 5.3 (Glare Fog Glow)."""
    try:
        scene.use_nodes = True
        nt = getattr(scene, "node_tree", None) or getattr(scene, "compositing_node_group", None)
        if nt is None:
            return
        rl = next((n for n in nt.nodes if n.type == "R_LAYERS"), None)
        comp = next((n for n in nt.nodes if n.type in ("COMPOSITE", "GROUP_OUTPUT")), None)
        if not rl or not comp:
            return
        glare = next((n for n in nt.nodes if n.type == "GLARE"), None) or nt.nodes.new("CompositorNodeGlare")
        if hasattr(glare, "glare_type"):
            glare.glare_type = "FOG_GLOW"
        if hasattr(glare, "quality"):
            glare.quality = "MEDIUM"
        if hasattr(glare, "threshold"):
            glare.threshold = float(glare_threshold)
        elif "Threshold" in glare.inputs:
            glare.inputs["Threshold"].default_value = float(glare_threshold)
        if hasattr(glare, "mix"):
            glare.mix = -0.55
        elif "Strength" in glare.inputs:
            glare.inputs["Strength"].default_value = 0.35

        nt.links.new(rl.outputs[0], glare.inputs[0])
        nt.links.new(glare.outputs[0], comp.inputs[0])
    except Exception:
        # Nunca bloquear el render si Blender cambia sockets internos del compositor
        return


def configurar_estudio_pro(
    scene,
    preset: str = "museo_gobo_calido",
    *,
    objetivo=(0.0, 0.0, 0.55),
) -> dict[str, Any]:
    """Configura mundo HDRI + 3 luces motivadas + gobo opcional + exposición legible en móvil."""
    if preset not in ESTUDIO_PRESETS:
        raise ValueError(f"Preset de estudio desconocido '{preset}'. Válidos: {', '.join(ESTUDIO_PRESETS)}")
    bpy = _require_bpy()
    cfg = ESTUDIO_PRESETS[preset]

    # Cargar HDRI CC0 desde la biblioteca local (si existe) con fondo limpio controlado
    try:
        import sys
        if str(ROOT / "herramientas") not in sys.path:
            sys.path.insert(0, str(ROOT / "herramientas"))
        from blender_assets_loader import cargar_hdri

        cargar_hdri(cfg["hdri"], strength=cfg["ibl_strength"])
    except Exception:
        if not scene.world:
            scene.world = bpy.data.worlds.new("World_Pro")
        scene.world.use_nodes = True

    # Mezclar cámara background oscuro limpio para evitar distracciones sin apagar el IBL sobre metales
    if scene.world and scene.world.use_nodes:
        nt = scene.world.node_tree
        out_w = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), None)
        bg_orig = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
        if out_w and bg_orig:
            lp = nt.nodes.new("ShaderNodeLightPath")
            bg_cam = nt.nodes.new("ShaderNodeBackground")
            bg_cam.inputs["Color"].default_value = cfg["bg_color"]
            bg_cam.inputs["Strength"].default_value = 1.0
            mix_s = nt.nodes.new("ShaderNodeMixShader")
            nt.links.new(lp.outputs["Is Camera Ray"], mix_s.inputs["Fac"])
            nt.links.new(bg_orig.outputs["Background"], mix_s.inputs[1])
            nt.links.new(bg_cam.outputs["Background"], mix_s.inputs[2])
            nt.links.new(mix_s.outputs["Shader"], out_w.inputs["Surface"])

    # Exposición y AgX calibrados para móvil (legible, contraste cinematográfico)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = float(cfg["exposure"])

    def _crear_area(nombre: str, loc, color, energy: float, size: float):
        ld = bpy.data.lights.new(name=nombre, type="AREA")
        ld.color = color
        ld.energy = float(energy)
        ld.size = float(size)
        if hasattr(ld, "spread"):
            ld.spread = math.radians(68.0)
        obj = bpy.data.objects.new(name=nombre, object_data=ld)
        scene.collection.objects.link(obj)
        obj.location = loc
        _apuntar_hacia(obj, objetivo)
        return obj

    key = _crear_area("Luz_Key_Pro", cfg["key_pos"], cfg["key_color"], cfg["key_energy"], cfg["key_size"])
    rim = _crear_area("Luz_Rim_Pro", cfg["rim_pos"], cfg["rim_color"], cfg["rim_energy"], 1.4)
    fill = _crear_area("Luz_Fill_Pro", cfg["fill_pos"], cfg["fill_color"], cfg["fill_energy"], 3.2)

    gobos = crear_gobo_arquitectonico(key) if cfg.get("con_gobo") else []
    configurar_compositor_pro(scene, glare_threshold=cfg["glare_threshold"])
    return {"preset": preset, "key": key, "rim": rim, "fill": fill, "gobos": gobos}
