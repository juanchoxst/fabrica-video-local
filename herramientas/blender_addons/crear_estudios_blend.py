"""Genera los 3 estudios .blend calibrados con Cycles OptiX + AgX + HDRIs CC0 de Poly Haven
para evitar escenas oscuras y ahorrar tokens en cada proyecto 3D del estudio.
"""
from pathlib import Path
import math
import bpy

BASE_3D = Path(__file__).resolve().parents[2] / "recursos" / "assets_3d"
HDRIS = BASE_3D / "hdris"
OUT_DIR = BASE_3D / "estudios_blend"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPTIX"
    scene.cycles.samples = 64
    scene.cycles.max_bounces = 8
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1920
    scene.render.fps = 30

    # Configurar OptiX en preferencias
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")

    # Color management AgX cinematográfico (nunca empasta altas luces ni sombras)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except Exception:
        scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.25
    return scene


def setup_world_hdri(scene, hdri_prefix: str, strength: float, fallback_color):
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength

    matches = sorted(HDRIS.glob(f"{hdri_prefix}*"))
    if matches:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(matches[0]))
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    else:
        bg.inputs["Color"].default_value = (*fallback_color, 1.0)
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_area_light(name, loc, rot_deg, energy, size, color):
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.energy = energy
    ldata.size = size
    ldata.color = color
    obj = bpy.data.objects.new(name, ldata)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    return obj


def add_camera(loc, target=(0, 0, 0.8), lens=50.0, fstop=2.4):
    cdata = bpy.data.cameras.new("CamaraHero")
    cdata.lens = lens
    cdata.dof.use_dof = True
    cdata.dof.aperture_fstop = fstop
    cam = bpy.data.objects.new("CamaraHero", cdata)
    bpy.context.collection.objects.link(cam)
    cam.location = loc

    tgt = bpy.data.objects.new("TargetHero", None)
    bpy.context.collection.objects.link(tgt)
    tgt.location = target
    cdata.dof.focus_object = tgt

    trk = cam.constraints.new(type="TRACK_TO")
    trk.target = tgt
    trk.track_axis = "TRACK_NEGATIVE_Z"
    trk.up_axis = "UP_Y"
    bpy.context.scene.camera = cam
    return cam, tgt


def add_cyclorama(color, roughness=0.65):
    bpy.ops.mesh.primitive_plane_add(size=18, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "SueloEstudio"
    mat = bpy.data.materials.new("MatSuelo")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    floor.data.materials.append(mat)
    return floor


def setup_physical_desert_sky(scene, elevation_deg=11.0, rotation_deg=48.0, strength=0.52):
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(elevation_deg)
    sky.sun_rotation = math.radians(rotation_deg)
    sky.air_density = 1.6
    if hasattr(sky, "aerosol_density"):
        sky.aerosol_density = 2.4
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def crear_todos():
    # 1. CGI Arquitectónico & Lujo Luminoso (NUNCA negro cerrado)
    sc = reset_scene()
    setup_world_hdri(sc, "studio_small_09", strength=0.85, fallback_color=(0.14, 0.17, 0.23))
    add_cyclorama((0.13, 0.16, 0.22), roughness=0.45)
    add_area_light("KeyDorada", (3.8, -3.5, 4.2), (52, 0, 42), energy=650, size=2.6, color=(1.0, 0.92, 0.78))
    add_area_light("FillArquitectonico", (-4.2, -2.2, 3.0), (60, 0, -58), energy=280, size=3.8, color=(0.82, 0.90, 1.0))
    add_area_light("RimChampan", (0.2, 4.5, 3.4), (-55, 0, 180), energy=420, size=2.0, color=(1.0, 0.88, 0.68))
    add_camera((0.0, -4.6, 1.85), target=(0, 0, 0.75), lens=50, fstop=2.4)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "estudio_lujo_luminoso.blend"))
    print("[OK] estudio_lujo_luminoso.blend")

    # 2. Diorama 3D Diurno + 2D Flat Limpio (crema/marfil solar)
    sc = reset_scene()
    sc.view_settings.exposure = 0.15
    setup_world_hdri(sc, "kloofendal_48d", strength=1.05, fallback_color=(0.95, 0.92, 0.86))
    fl = add_cyclorama((0.95, 0.92, 0.87), roughness=0.82)
    fl.is_shadow_catcher = False
    add_area_light("SolCalido", (4.5, -3.5, 6.0), (42, 0, 48), energy=900, size=2.2, color=(1.0, 0.96, 0.88))
    add_area_light("ReboteCielo", (-4.0, -2.5, 4.2), (55, 0, -52), energy=360, size=4.5, color=(0.88, 0.94, 1.0))
    add_camera((3.6, -4.4, 3.1), target=(0, 0, 0.6), lens=55, fstop=3.2)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "diorama_diurno.blend"))
    print("[OK] diorama_diurno.blend")

    # 3. Escena Bíblica / 2.5D Cálida Cinematográfica (cielo físico limpio sin edificios modernos)
    sc = reset_scene()
    sc.view_settings.exposure = -0.05
    setup_physical_desert_sky(sc, elevation_deg=11.0, rotation_deg=48.0, strength=0.52)
    add_cyclorama((0.46, 0.35, 0.24), roughness=0.88)
    add_area_light("SolVentana", (4.2, -2.8, 3.8), (56, 0, 56), energy=180, size=2.4, color=(1.0, 0.86, 0.64))
    add_area_light("FillCalido", (-3.8, -3.0, 2.8), (64, 0, -48), energy=95, size=3.8, color=(0.92, 0.84, 0.74))
    add_camera((0.0, -4.4, 1.65), target=(0, 0, 0.85), lens=50, fstop=2.2)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "biblico_calido.blend"))
    print("[OK] biblico_calido.blend")


if __name__ == "__main__":
    crear_todos()
