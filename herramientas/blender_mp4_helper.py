"""
Motor reutilizable de Blender 5.3 Directo a MP4 — Estudio Fábrica de vídeo.
Soporta salida directa a .mp4 (H.264 / yuv420p / 30 fps nativos, CERO carpetas de miles de PNGs) en dos modos:
  1. `configurar_eevee_mp4`: Blender 5.3 EEVEE en GPU RTX 5070 (ultra rápido: ~15-45 s por toma).
  2. `configurar_cycles_optix_mp4`: Blender 5.3 Cycles OptiX en RTX 5070 (máximo cine / piezas estrella).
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
