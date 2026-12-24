"""
Motor reutilizable de Blender 5.3 Directo a MP4 — Estudio Fábrica de vídeo.
Soporta salida directa a .mp4 (H.264 / yuv420p / 30 fps nativos, CERO carpetas de miles de PNGs) en dos modos:
  1. `configurar_eevee_mp4`: Blender 5.3 EEVEE en GPU RTX 5070 (ultra rápido: ~15-45 s por toma).
  2. `configurar_cycles_optix_mp4`: Blender 5.3 Cycles OptiX en RTX 5070 (máximo cine / piezas estrella).

También incluye `agregar_recorte_25d` para insertar ilustraciones 2D Editorial Gouache sin bordes
DENTRO de la escena 3D recibiendo luz y proyectando sombra real sobre el suelo.
"""
from pathlib import Path
import bpy


def _configurar_salida_mp4(scene, salida_mp4: str, width: int, height: int, fps: int = 30) -> None:
    out_path = Path(salida_mp4).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = 100
    scene.render.fps = int(fps)
    scene.render.fps_base = 1.0
    scene.render.filepath = str(out_path)

    # Salida directa a MP4 en Blender 5.3 (sin secuencias PNG intermedias)
    # Blender 5.x usa media_type = 'VIDEO' + file_format = 'FFMPEG'
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    # GOP corto (15) sin B-frames para seek exacto dentro de HyperFrames (<video>)
    scene.render.ffmpeg.gopsize = 15
    scene.render.ffmpeg.max_b_frames = 0
    scene.render.ffmpeg.audio_codec = "NONE"

    # Gestión de color AgX cinematográfica estándar del estudio
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass


def configurar_eevee_mp4(
    scene,
    salida_mp4: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    samples: int = 32,
    raytracing: bool = True,
    motion_blur: bool = True,
    shutter: float = 0.5,
) -> None:
    """
    Configura Blender 5.3 EEVEE (tiempo real en GPU RTX 5070) con salida directa a MP4 y Motion Blur real.
    """
    try:
        scene.render.engine = "BLENDER_EEVEE"
    except Exception:
        scene.render.engine = "BLENDER_EEVEE_NEXT"

    if hasattr(scene, "eevee"):
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = int(samples)
        if hasattr(eevee, "use_shadows"):
            eevee.use_shadows = True
        if hasattr(eevee, "use_raytracing"):
            eevee.use_raytracing = bool(raytracing)
        if hasattr(eevee, "use_volumetric_shadows"):
            eevee.use_volumetric_shadows = True

    scene.render.use_motion_blur = bool(motion_blur)
    scene.render.motion_blur_shutter = float(shutter)
    _configurar_salida_mp4(scene, salida_mp4, width, height, fps)


def configurar_cycles_optix_mp4(
    scene,
    salida_mp4: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    samples: int = 64,
    max_bounces: int = 6,
    motion_blur: bool = True,
    shutter: float = 0.5,
) -> None:
    """
    Configura Blender 5.3 Cycles con RTX 5070 OPTIX explícito, Motion Blur real y salida directa a MP4.
    """
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")

    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPTIX"
    scene.cycles.max_bounces = int(max_bounces)
    scene.cycles.diffuse_bounces = min(4, int(max_bounces))
    scene.cycles.glossy_bounces = min(4, int(max_bounces))
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = bool(motion_blur)
    scene.render.motion_blur_shutter = float(shutter)

    _configurar_salida_mp4(scene, salida_mp4, width, height, fps)


def agregar_recorte_25d(
    nombre: str,
    ruta_png: str,
    ubicacion=(0.0, 0.0, 0.0),
    altura: float = 1.75,
    rotacion_z: float = 0.0,
    roughness: float = 0.88,
):
    """
    Inserta una ilustración 2D Editorial Gouache (PNG alfa) DENTRO de la escena 3D de Blender
    como plano vertical con material mate de papel recibiendo luz y proyectando sombra real.
    """
    img = bpy.data.images.load(str(Path(ruta_png).resolve()), check_existing=True)
    aspect = (img.size[0] / img.size[1]) if (img.size[0] and img.size[1]) else 0.65
    ancho = altura * aspect

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(ubicacion[0], ubicacion[1], ubicacion[2] + altura * 0.5))
    plano = bpy.context.active_object
    plano.name = nombre
    plano.scale = (ancho, altura, 1.0)
    plano.rotation_euler = (1.5707963, 0.0, rotacion_z)

    mat = bpy.data.materials.new(name=f"Mat25D_{nombre}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.08

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Compatibilidad EEVEE alpha clip/dithered para sombras limpias
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    plano.data.materials.append(mat)
    return plano

PERFILES_ESTUDIO = {
    "boceto": (360,640,8),
    "previa": (540,960,16),
    "produccion": (1080,1920,32),
    "cine": (1080,1920,64)
}

def configurar_perfil(scene, salida_mp4, perfil="previa", horizontal=False):
    """Aplica un perfil. Usar solo después de la aprobación correspondiente."""
    w,h,samples=PERFILES_ESTUDIO[perfil]
    if horizontal:
        w,h=(3840,2160) if perfil in ("cine","produccion") else (h,w)
    fn=configurar_cycles_optix_mp4 if perfil=="cine" else configurar_eevee_mp4
    fn(scene,salida_mp4,width=w,height=h,fps=30,samples=samples)
