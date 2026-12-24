r"""
Biblioteca Permanente de Entornos, Iluminación Cinematográfica y Materiales PBR Aeronáuticos — Blender 5.3.
Estudio Fábrica de vídeo.

Resuelve de forma determinista y reutilizable (0 tokens extra por escena):
  1. Presets de iluminación/atmósfera realistas (`configurar_entorno`):
     - `noche_amazonica`: noche tropical real oscura, niebla húmeda de profundidad y bloom óptico.
     - `cabina_nocturna`: oscuridad exterior real, halo emisivo en instrumentos y luz lunar tenue.
     - `aeropuerto_nocturno`: pista oscura real con halos/bloom ópticos en luces de pista y PAPI.
     - `estudio_investigacion`: iluminación neutra sobria para briefing/documental.
  2. Compositor cinematográfico rápido (`configurar_compositor_cine`): Mist Pass + Glare Fog Glow en GPU (~0.01s/f).
  3. Materiales PBR aeronáuticos y de pista (`material_aviacion_pbr`): aluminio pintado con líneas de paneles,
     micro-suciedad procedural, variaciones de rugosidad, metal de turbina, caucho, vidrio y asfalto húmedo.
  4. Calibrador de vegetación amazónica (`tintar_selva_amazonica`): lleva los árboles Poly Haven a verde
     esmeralda húmedo tropical profundo (nunca olivo seco de monte mediterráneo).
"""
from __future__ import annotations

import bpy
from blender_assets_loader import cargar_hdri

ENTORNO_PRESETS: dict[str, dict] = {
    "noche_amazonica": {
        "hdri": "rogland_moonlit_night_2k",
        "ibl_strength": 0.14,
        "horizon": (0.018, 0.036, 0.068, 1.0),
        "zenith": (0.003, 0.006, 0.015, 1.0),
        "exposure": -0.35,
        "mist_start": 3.0,
        "mist_depth": 22.0,
        "mist_strength": 0.84,
        "mist_color": (0.025, 0.048, 0.088, 1.0),
        "glare_threshold": 1.8,
        "glare_strength": 0.55,
        "glare_size": 0.65,
    },
    "cabina_nocturna": {
        "hdri": "rogland_moonlit_night_2k",
        "ibl_strength": 0.08,
        "horizon": (0.015, 0.032, 0.060, 1.0),
        "zenith": (0.002, 0.005, 0.012, 1.0),
        "exposure": -0.25,
        "mist_start": 1.6,
        "mist_depth": 11.0,
        "mist_strength": 0.88,
        "mist_color": (0.045, 0.075, 0.125, 1.0),
        "glare_threshold": 1.3,
        "glare_strength": 0.50,
        "glare_size": 0.55,
    },
    "aeropuerto_nocturno": {
        "hdri": "rogland_moonlit_night_2k",
        "ibl_strength": 0.09,
        "horizon": (0.014, 0.028, 0.052, 1.0),
        "zenith": (0.002, 0.004, 0.010, 1.0),
        "exposure": -0.40,
        "mist_start": 4.0,
        "mist_depth": 28.0,
        "mist_strength": 0.82,
        "mist_color": (0.024, 0.042, 0.072, 1.0),
        "glare_threshold": 1.1,
        "glare_strength": 0.72,
        "glare_size": 0.72,
    },
    "estudio_investigacion": {
        "hdri": "studio_small_09_2k",
        "ibl_strength": 0.30,
        "horizon": (0.025, 0.035, 0.055, 1.0),
        "zenith": (0.012, 0.018, 0.030, 1.0),
        "exposure": -0.05,
        "mist_start": 8.0,
        "mist_depth": 40.0,
        "mist_strength": 0.0,
        "mist_color": (0.03, 0.04, 0.06, 1.0),
        "glare_threshold": 2.4,
        "glare_strength": 0.25,
        "glare_size": 0.45,
    },
    "documental_fern": {
        "hdri": "studio_small_09_2k",
        "ibl_strength": 0.16,
        "horizon": (0.035, 0.055, 0.085, 1.0),
        "zenith": (0.010, 0.018, 0.034, 1.0),
        "exposure": -0.10,
        "mist_start": 3.5,
        "mist_depth": 18.0,
        "mist_strength": 0.62,
        "mist_color": (0.032, 0.050, 0.082, 1.0),
        "glare_threshold": 1.35,
        "glare_strength": 0.42,
        "glare_size": 0.60,
        "key_color": (1.0, 0.84, 0.66),
        "key_energy": 180.0,
        "rim_color": (0.36, 0.72, 1.0),
        "rim_energy": 240.0,
        "fill_color": (0.28, 0.42, 0.68),
        "fill_energy": 28.0,
    },
    "misterio_lemmino": {
        "hdri": "rogland_moonlit_night_2k",
        "ibl_strength": 0.10,
        "horizon": (0.014, 0.020, 0.030, 1.0),
        "zenith": (0.004, 0.006, 0.011, 1.0),
        "exposure": -0.20,
        "mist_start": 2.8,
        "mist_depth": 15.0,
        "mist_strength": 0.72,
        "mist_color": (0.016, 0.024, 0.038, 1.0),
        "glare_threshold": 1.15,
        "glare_strength": 0.58,
        "glare_size": 0.68,
        "key_color": (0.86, 0.92, 1.0),
        "key_energy": 165.0,
        "rim_color": (1.0, 0.62, 0.28),
        "rim_energy": 210.0,
        "fill_color": (0.18, 0.28, 0.44),
        "fill_energy": 18.0,
    },
    "hora_dorada_epica": {
        "hdri": "rogland_sunset_2k",
        "ibl_strength": 0.48,
        "horizon": (0.48, 0.26, 0.12, 1.0),
        "zenith": (0.07, 0.11, 0.20, 1.0),
        "exposure": -0.15,
        "mist_start": 5.0,
        "mist_depth": 24.0,
        "mist_strength": 0.52,
        "mist_color": (0.42, 0.24, 0.11, 1.0),
        "glare_threshold": 1.45,
        "glare_strength": 0.44,
        "glare_size": 0.62,
        "key_color": (1.0, 0.76, 0.44),
        "key_energy": 260.0,
        "rim_color": (1.0, 0.88, 0.62),
        "rim_energy": 190.0,
        "fill_color": (0.34, 0.48, 0.74),
        "fill_energy": 36.0,
    },
    "interior_ventana_rayos": {
        "hdri": "small_cave_2k",
        "ibl_strength": 0.12,
        "horizon": (0.022, 0.024, 0.028, 1.0),
        "zenith": (0.008, 0.010, 0.014, 1.0),
        "exposure": -0.10,
        "mist_start": 2.5,
        "mist_depth": 14.0,
        "mist_strength": 0.48,
        "mist_color": (0.06, 0.055, 0.048, 1.0),
        "glare_threshold": 1.25,
        "glare_strength": 0.50,
        "glare_size": 0.65,
        "key_color": (1.0, 0.86, 0.64),
        "key_energy": 320.0,
        "rim_color": (0.55, 0.74, 1.0),
        "rim_energy": 140.0,
        "fill_color": (0.24, 0.30, 0.42),
        "fill_energy": 20.0,
    },
    "lluvia_urbana_nocturna": {
        "hdri": "approaching_storm_2k",
        "ibl_strength": 0.14,
        "horizon": (0.018, 0.042, 0.062, 1.0),
        "zenith": (0.005, 0.012, 0.024, 1.0),
        "exposure": -0.25,
        "mist_start": 3.0,
        "mist_depth": 18.0,
        "mist_strength": 0.68,
        "mist_color": (0.022, 0.048, 0.072, 1.0),
        "glare_threshold": 1.10,
        "glare_strength": 0.65,
        "glare_size": 0.70,
        "key_color": (0.32, 0.78, 1.0),
        "key_energy": 190.0,
        "rim_color": (1.0, 0.52, 0.18),
        "rim_energy": 260.0,
        "fill_color": (0.16, 0.30, 0.45),
        "fill_energy": 22.0,
    },
    "laboratorio_limpio": {
        "hdri": "studio_small_09_2k",
        "ibl_strength": 0.45,
        "horizon": (0.10, 0.14, 0.19, 1.0),
        "zenith": (0.05, 0.08, 0.12, 1.0),
        "exposure": 0.0,
        "mist_start": 6.0,
        "mist_depth": 28.0,
        "mist_strength": 0.25,
        "mist_color": (0.10, 0.14, 0.19, 1.0),
        "glare_threshold": 1.8,
        "glare_strength": 0.30,
        "glare_size": 0.50,
        "key_color": (0.96, 0.98, 1.0),
        "key_energy": 210.0,
        "rim_color": (0.40, 0.82, 1.0),
        "rim_energy": 170.0,
        "fill_color": (0.70, 0.80, 0.92),
        "fill_energy": 55.0,
    },
}


def configurar_compositor_cine(
    scene,
    mist_strength: float = 0.82,
    mist_color=(0.025, 0.048, 0.088, 1.0),
    mist_start: float = 3.0,
    mist_depth: float = 22.0,
    glare_threshold: float = 1.4,
    glare_strength: float = 0.55,
    glare_size: float = 0.65,
) -> None:
    """Arma el Compositor de Blender 5.3 con Mist Pass (niebla por profundidad) + Glare Fog Glow (halos reales)."""
    scene.use_nodes = True
    use_mist = mist_strength > 0.01
    for vl in scene.view_layers:
        vl.use_pass_mist = use_mist
    if use_mist and scene.world:
        scene.world.mist_settings.use_mist = True
        scene.world.mist_settings.start = float(mist_start)
        scene.world.mist_settings.depth = float(mist_depth)
        scene.world.mist_settings.falloff = "QUADRATIC"

    ng = bpy.data.node_groups.new("CompCine", "CompositorNodeTree")
    scene.compositing_node_group = ng
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    rl = ng.nodes.new("CompositorNodeRLayers")
    out = ng.nodes.new("NodeGroupOutput")

    cur_socket = rl.outputs["Image"]

    if use_mist and "Mist" in rl.outputs:
        mul = ng.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = float(mist_strength)

        mix = ng.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs["B"].default_value = tuple(mist_color)

        ng.links.new(rl.outputs["Mist"], mul.inputs[0])
        ng.links.new(mul.outputs["Value"], mix.inputs["Factor"])
        ng.links.new(cur_socket, mix.inputs["A"])
        cur_socket = mix.outputs["Result"]

    if glare_strength > 0.01:
        glare = ng.nodes.new("CompositorNodeGlare")
        if "Type" in glare.inputs:
            glare.inputs["Type"].default_value = "Fog Glow"
        if "Quality" in glare.inputs:
            glare.inputs["Quality"].default_value = "Medium"
        if "Threshold" in glare.inputs:
            glare.inputs["Threshold"].default_value = float(glare_threshold)
        if "Strength" in glare.inputs:
            glare.inputs["Strength"].default_value = float(glare_strength)
        if "Size" in glare.inputs:
            glare.inputs["Size"].default_value = float(glare_size)
        ng.links.new(cur_socket, glare.inputs["Image"])
        cur_socket = glare.outputs["Image"]

    ng.links.new(cur_socket, out.inputs["Image"])


def configurar_entorno(scene, preset: str = "documental_fern", **overrides) -> dict:
    """Aplica entorno Blender 5.3. Para escenas nuevas preferir `blender_lookdev_pro.configurar_estudio_pro`."""
    cfg = dict(ENTORNO_PRESETS.get(preset, ENTORNO_PRESETS["documental_fern"]))
    cfg.update(overrides)

    cargar_hdri(cfg["hdri"], strength=cfg["ibl_strength"], rotacion_z_deg=25)
    world = scene.world
    nt = world.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    bg_ibl = next(n for n in nt.nodes if n.type == "BACKGROUND")

    lp = nt.nodes.new("ShaderNodeLightPath")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = tuple(cfg["horizon"])
    ramp.color_ramp.elements[1].position = 0.38
    ramp.color_ramp.elements[1].color = tuple(cfg["zenith"])

    bg_cam = nt.nodes.new("ShaderNodeBackground")
    bg_cam.inputs["Strength"].default_value = 1.0

    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg_cam.inputs["Color"])
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(bg_ibl.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - High Contrast" if "noche" in preset or "aeropuerto" in preset else "AgX - Medium High Contrast"
        scene.view_settings.exposure = float(cfg["exposure"])
    except Exception:
        pass

    configurar_compositor_cine(
        scene,
        mist_strength=cfg["mist_strength"],
        mist_color=cfg["mist_color"],
        mist_start=cfg["mist_start"],
        mist_depth=cfg["mist_depth"],
        glare_threshold=cfg["glare_threshold"],
        glare_strength=cfg["glare_strength"],
        glare_size=cfg["glare_size"],
    )
    return cfg


def agregar_luz_tres_puntos(
    target: tuple[float, float, float] = (0.0, 0.0, 1.1),
    preset: str = "documental_fern",
    escala_dist: float = 1.0,
) -> dict:
    """Crea iluminación cinematográfica motivada de 3 puntos (Key + Rim + Fill bajo) apuntando al sujeto."""
    from mathutils import Vector

    cfg = ENTORNO_PRESETS.get(preset, ENTORNO_PRESETS["documental_fern"])
    tx, ty, tz = target
    d = float(escala_dist)

    def _area(nombre: str, pos, color, energia: float, size: float):
        ld = bpy.data.lights.new(nombre, type="AREA")
        ld.color = color
        ld.energy = float(energia)
        ld.size = float(size)
        lo = bpy.data.objects.new(nombre, ld)
        lo.location = pos
        bpy.context.collection.objects.link(lo)
        lo.rotation_euler = (Vector(target) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
        return lo

    key = _area("Luz_Key", (tx + 3.2 * d, ty - 2.6 * d, tz + 2.4 * d), cfg.get("key_color", (1.0, 0.86, 0.68)), cfg.get("key_energy", 190.0), 1.8 * d)
    rim = _area("Luz_Rim", (tx - 2.6 * d, ty + 3.4 * d, tz + 2.2 * d), cfg.get("rim_color", (0.40, 0.76, 1.0)), cfg.get("rim_energy", 220.0), 1.2 * d)
    fill = _area("Luz_Fill", (tx - 3.6 * d, ty - 2.2 * d, tz + 1.3 * d), cfg.get("fill_color", (0.28, 0.42, 0.68)), cfg.get("fill_energy", 26.0), 3.4 * d)
    return {"key": key, "rim": rim, "fill": fill}


def agregar_volumen_acotado(
    ubicacion: tuple[float, float, float] = (0.0, 1.0, 1.8),
    tamano: tuple[float, float, float] = (7.5, 9.0, 4.5),
    densidad: float = 0.018,
    anisotropia: float = 0.62,
    color: tuple[float, float, float] = (0.82, 0.88, 0.96),
    nombre: str = "VolumenCine_Acotado",
):
    """Caja Principled Volume localizada para god rays reales sin saturar una GPU de 8 GB VRAM."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=ubicacion)
    box = bpy.context.active_object
    box.name = nombre
    box.scale = tamano
    box.display_type = "WIRE"

    mat = bpy.data.materials.new(f"Mat_{nombre}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (*color, 1.0)
    vol.inputs["Density"].default_value = float(densidad)
    vol.inputs["Anisotropy"].default_value = float(anisotropia)
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    box.data.materials.append(mat)
    return box


def material_aviacion_pbr(tipo: str, nombre: str | None = None):
    """
    Biblioteca permanente de materiales PBR aeronáuticos con paneles, micro-suciedad y variación de rugosidad.
    Tipos: `aluminio_blanco`, `aluminio_rojo`, `aluminio_azul_marino`, `metal_turbina`,
           `caucho_neumatico`, `vidrio_cabina`, `asfalto_humedo`.
    """
    mat_name = nombre or f"AeroPBR_{tipo}"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]

    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tc = nt.nodes.new("ShaderNodeTexCoord")

    def _ruido_suciedad(base_rgb, dirt_rgb, rough_min, rough_max, metallic, panel_scale=6.5, bump_str=0.06):
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 3.8
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.62
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

        mix_col = nt.nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.inputs["A"].default_value = (*base_rgb, 1.0)
        mix_col.inputs["B"].default_value = (*dirt_rgb, 1.0)
        ramp_d = nt.nodes.new("ShaderNodeValToRGB")
        ramp_d.color_ramp.elements[0].position = 0.42
        ramp_d.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        ramp_d.color_ramp.elements[1].position = 0.85
        ramp_d.color_ramp.elements[1].color = (0.28, 0.28, 0.28, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp_d.inputs["Fac"])
        nt.links.new(ramp_d.outputs["Color"], mix_col.inputs["Factor"])

        # Líneas sutiles de paneles de fuselaje (Brick con mortero fino)
        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.offset = 0.5
        brick.inputs["Scale"].default_value = panel_scale
        brick.inputs["Mortar Size"].default_value = 0.012
        brick.inputs["Mortar Smooth"].default_value = 0.15
        brick.inputs["Color1"].default_value = (1.0, 1.0, 1.0, 1.0)
        brick.inputs["Color2"].default_value = (0.94, 0.94, 0.94, 1.0)
        brick.inputs["Mortar"].default_value = (0.58, 0.58, 0.60, 1.0)
        nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])

        mul_panel = nt.nodes.new("ShaderNodeMix")
        mul_panel.data_type = "RGBA"
        mul_panel.blend_type = "MULTIPLY"
        mul_panel.inputs["Factor"].default_value = 0.35
        nt.links.new(mix_col.outputs["Result"], mul_panel.inputs["A"])
        nt.links.new(brick.outputs["Color"], mul_panel.inputs["B"])
        nt.links.new(mul_panel.outputs["Result"], bsdf.inputs["Base Color"])

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.inputs["To Min"].default_value = rough_min
        map_r.inputs["To Max"].default_value = rough_max
        nt.links.new(noise.outputs["Fac"], map_r.inputs["Value"])
        nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_str
        bump.inputs["Distance"].default_value = 0.008
        nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        bsdf.inputs["Metallic"].default_value = metallic
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.18

    if tipo == "aluminio_blanco":
        _ruido_suciedad((0.82, 0.83, 0.85), (0.52, 0.50, 0.48), 0.24, 0.46, metallic=0.32, panel_scale=5.5, bump_str=0.07)
    elif tipo == "aluminio_rojo" or tipo.startswith("aluminio_rojo_"):
        _ruido_suciedad((0.68, 0.07, 0.06), (0.32, 0.04, 0.04), 0.26, 0.44, metallic=0.28, panel_scale=5.5, bump_str=0.06)
    elif tipo == "aluminio_azul_marino":
        _ruido_suciedad((0.04, 0.12, 0.30), (0.02, 0.05, 0.12), 0.26, 0.48, metallic=0.35, panel_scale=5.5, bump_str=0.06)
    elif tipo == "metal_turbina":
        _ruido_suciedad((0.46, 0.48, 0.52), (0.16, 0.16, 0.18), 0.18, 0.38, metallic=0.90, panel_scale=9.0, bump_str=0.08)
    elif tipo == "caucho_neumatico":
        bsdf.inputs["Base Color"].default_value = (0.025, 0.027, 0.030, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.82
    elif tipo == "vidrio_cabina":
        bsdf.inputs["Base Color"].default_value = (0.015, 0.035, 0.06, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.15
        bsdf.inputs["Roughness"].default_value = 0.05
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (0.95, 0.55, 0.18, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 0.45
    elif tipo == "asfalto_humedo":
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 12.0
        noise.inputs["Detail"].default_value = 8.0
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

        bsdf.inputs["Base Color"].default_value = (0.028, 0.032, 0.038, 1.0)
        # Charcos de humedad nocturna en pista (reflejos discretos de las luces!)
        ramp_w = nt.nodes.new("ShaderNodeValToRGB")
        ramp_w.color_ramp.elements[0].position = 0.36
        ramp_w.color_ramp.elements[0].color = (0.18, 0.18, 0.18, 1.0)
        ramp_w.color_ramp.elements[1].position = 0.62
        ramp_w.color_ramp.elements[1].color = (0.78, 0.78, 0.78, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp_w.inputs["Fac"])
        nt.links.new(ramp_w.outputs["Color"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.18
        bump.inputs["Distance"].default_value = 0.02
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.45

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def tintar_selva_amazonica(root_obj) -> None:
    """Ajusta los materiales de vegetación importada a verde esmeralda amazónico húmedo profundo."""
    visitados = set()
    for ob in [root_obj] + list(root_obj.children_recursive):
        if ob.type != "MESH" or not ob.data:
            continue
        for mat in ob.data.materials:
            if not mat or mat.name in visitados or not mat.use_nodes:
                continue
            visitados.add(mat.name)
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf:
                continue
            bc = bsdf.inputs["Base Color"]
            if bc.is_linked:
                src = bc.links[0].from_socket
                nt.links.remove(bc.links[0])
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.blend_type = "MULTIPLY"
                mix.inputs["Factor"].default_value = 0.55
                mix.inputs["B"].default_value = (0.28, 0.52, 0.26, 1.0)
                nt.links.new(src, mix.inputs["A"])
                nt.links.new(mix.outputs["Result"], bc)
            if not bsdf.inputs["Roughness"].is_linked:
                bsdf.inputs["Roughness"].default_value = 0.42
