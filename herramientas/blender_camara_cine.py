"""Motor de Cinematografía 3D Puro para Blender 5.3 (Estilo Maestro #7).

Implementa las prácticas estándar de estudios 3D y documentales de alto nivel
(cámara sobre curva Bézier, Damped Track a objetivo, Rack Focus DOF independiente,
lentes por intención emocional, respiración handheld sutil, texto 3D diegético
y límite seguro para GPUs de 8 GB VRAM).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

LENTES_CINE: dict[str, dict[str, float]] = {
    "epico_24": {"lens_mm": 24.0, "fstop": 5.6, "blades": 7},
    "narrativo_35": {"lens_mm": 35.0, "fstop": 3.5, "blades": 7},
    "humano_50": {"lens_mm": 50.0, "fstop": 2.4, "blades": 7},
    "retrato_85": {"lens_mm": 85.0, "fstop": 1.8, "blades": 9},
    "tele_120": {"lens_mm": 120.0, "fstop": 2.0, "blades": 9},
}


def obtener_lente(nombre: str) -> dict[str, float]:
    clave = (nombre or "humano_50").strip().lower()
    if clave not in LENTES_CINE:
        raise ValueError(f"Lente desconocida '{clave}'. Disponibles: {', '.join(sorted(LENTES_CINE))}")
    return dict(LENTES_CINE[clave])


def _require_bpy():
    import bpy  # type: ignore
    return bpy


def configurar_limite_vram_8gb(scene, max_tex: int = 2048) -> None:
    """Protege GPUs de 8 GB VRAM evitando desbordes por texturas 4K/8K y manteniendo BVH."""
    scene.render.use_simplify = True
    tex_str = str(int(max_tex))
    if hasattr(scene.render, "simplify_volumes"):
        scene.render.simplify_volumes = 0.75
    if hasattr(scene.cycles, "texture_limit_render"):
        try:
            scene.cycles.texture_limit_render = tex_str
        except Exception:
            pass
    if hasattr(scene.render, "use_persistent_data"):
        scene.render.use_persistent_data = True


def _set_fcurve_interpolation(obj, modo: str = "BEZIER") -> None:
    ad = getattr(obj, "animation_data", None)
    act = getattr(ad, "action", None)
    if not act:
        return
    # Compatibilidad Blender 4.x y 5.x (Action Layers / Channelbags)
    fcurves = []
    if hasattr(act, "fcurves"):
        fcurves = list(act.fcurves)
    elif hasattr(act, "layers"):
        for layer in act.layers:
            for strip in getattr(layer, "strips", []):
                for cb in getattr(strip, "channelbags", []):
                    fcurves.extend(cb.fcurves)
    for fc in fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = modo


def crear_rig_camara_cine(
    scene,
    nombre: str = "CamCine",
    pos_cam: tuple[float, float, float] = (0.0, -5.0, 1.55),
    pos_target: tuple[float, float, float] = (0.0, 0.0, 1.25),
    lente: str | float = "humano_50",
    fstop: float | None = None,
    handheld: float = 0.0,
) -> dict[str, Any]:
    """Crea cámara cinematográfica con Empty_Target (Damped Track) y Empty_Focus (DOF)."""
    bpy = _require_bpy()
    if isinstance(lente, str):
        cfg = obtener_lente(lente)
        lens_mm = cfg["lens_mm"]
        ap = fstop if fstop is not None else cfg["fstop"]
        blades = int(cfg["blades"])
    else:
        lens_mm = float(lente)
        ap = float(fstop if fstop is not None else 2.4)
        blades = 7

    target = bpy.data.objects.new(f"{nombre}_Target", None)
    target.empty_display_type = "PLAIN_AXES"
    target.empty_display_size = 0.25
    target.location = pos_target
    bpy.context.collection.objects.link(target)

    focus = bpy.data.objects.new(f"{nombre}_Focus", None)
    focus.empty_display_type = "SPHERE"
    focus.empty_display_size = 0.16
    focus.location = pos_target
    bpy.context.collection.objects.link(focus)

    cdata = bpy.data.cameras.new(nombre)
    cdata.lens = lens_mm
    cdata.sensor_width = 36.0
    cdata.clip_start = 0.05
    cdata.clip_end = 500.0
    cdata.dof.use_dof = True
    cdata.dof.focus_object = focus
    cdata.dof.aperture_fstop = float(ap)
    cdata.dof.aperture_blades = blades

    cam = bpy.data.objects.new(nombre, cdata)
    cam.location = pos_cam
    bpy.context.collection.objects.link(cam)

    # Seguimiento suave al objetivo sin gimbal lock
    tr = cam.constraints.new(type="TRACK_TO")
    tr.target = target
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"

    scene.camera = cam

    if handheld and handheld > 0.0:
        aplicar_handheld_sutil(target, fuerza=float(handheld))

    return {"cam": cam, "target": target, "focus": focus}


def aplicar_handheld_sutil(obj, fuerza: float = 0.035, escala: float = 28.0) -> None:
    """Agrega micro-respiración orgánica al objetivo o cámara mediante F-Curve Noise."""
    bpy = _require_bpy()
    obj.keyframe_insert(data_path="location", frame=1)
    ad = getattr(obj, "animation_data", None)
    act = getattr(ad, "action", None)
    if not act:
        return
    fcurves = []
    if hasattr(act, "fcurves"):
        fcurves = list(act.fcurves)
    elif hasattr(act, "layers"):
        for layer in act.layers:
            for strip in getattr(layer, "strips", []):
                for cb in getattr(strip, "channelbags", []):
                    fcurves.extend(cb.fcurves)
    for idx, fc in enumerate(fcurves):
        if fc.data_path != "location":
            continue
        mod = fc.modifiers.new(type="NOISE")
        mod.scale = float(escala) + idx * 7.0
        mod.strength = float(fuerza) * (0.65 if idx == 1 else 1.0)
        mod.phase = float(idx * 19.3)


def animar_dolly_curva(
    rig: dict[str, Any],
    puntos: list[tuple[float, float, float]],
    f_inicio: int = 1,
    f_fin: int = 120,
    interpolacion: str = "BEZIER",
):
    """Mueve la cámara sobre una curva Bézier 3D real con Follow Path (cero rigidez lineal)."""
    bpy = _require_bpy()
    if len(puntos) < 2:
        raise ValueError("Se necesitan al menos 2 puntos 3D para crear una curva de cámara.")

    cam = rig["cam"]
    cdata = bpy.data.curves.new(f"{cam.name}_PathData", type="CURVE")
    cdata.dimensions = "3D"
    cdata.resolution_u = 32
    spline = cdata.splines.new("BEZIER")
    spline.bezier_points.add(len(puntos) - 1)
    for i, pt in enumerate(puntos):
        bp = spline.bezier_points[i]
        bp.co = pt
        bp.handle_left_type = "AUTO"
        bp.handle_right_type = "AUTO"

    curve_obj = bpy.data.objects.new(f"{cam.name}_Path", cdata)
    bpy.context.collection.objects.link(curve_obj)

    # Patrón de estudio: un Empty_Mount sigue la curva y la cámara es hija suya,
    # así TRACK_TO siempre se evalúa desde la posición real mundial sobre la curva.
    mount = bpy.data.objects.new(f"{cam.name}_Mount", None)
    mount.location = (0.0, 0.0, 0.0)
    bpy.context.collection.objects.link(mount)

    fp = mount.constraints.new(type="FOLLOW_PATH")
    fp.target = curve_obj
    fp.use_fixed_location = True
    fp.offset_factor = 0.0
    fp.keyframe_insert(data_path="offset_factor", frame=int(f_inicio))
    fp.offset_factor = 1.0
    fp.keyframe_insert(data_path="offset_factor", frame=int(f_fin))
    _set_fcurve_interpolation(mount, interpolacion)

    cam.parent = mount
    cam.location = (0.0, 0.0, 0.0)
    rig["mount"] = mount
    rig["path"] = curve_obj
    return curve_obj


def animar_orbita(
    rig: dict[str, Any],
    centro: tuple[float, float, float],
    radio: float,
    ang_ini_deg: float,
    ang_fin_deg: float,
    altura_ini: float,
    altura_fin: float,
    f_inicio: int = 1,
    f_fin: int = 120,
    pasos: int = 5,
    interpolacion: str = "LINEAR",
):
    """Genera una órbita cinematográfica suave alrededor de un punto 3D."""
    cx, cy, _ = centro
    pts: list[tuple[float, float, float]] = []
    n = max(3, int(pasos))
    for i in range(n):
        t = i / (n - 1)
        ang = math.radians(ang_ini_deg + (ang_fin_deg - ang_ini_deg) * t)
        z = altura_ini + (altura_fin - altura_ini) * t
        pts.append((cx + math.sin(ang) * radio, cy - math.cos(ang) * radio, z))
    return animar_dolly_curva(rig, pts, f_inicio=f_inicio, f_fin=f_fin, interpolacion=interpolacion)


def animar_rack_focus(
    rig: dict[str, Any],
    pos_a: tuple[float, float, float],
    pos_b: tuple[float, float, float],
    f_inicio: int,
    f_fin: int,
    fstop_ini: float | None = None,
    fstop_fin: float | None = None,
) -> None:
    """Ejecuta un cambio de foco cinematográfico (Rack Focus) moviendo el Empty_Focus."""
    focus = rig["focus"]
    cam = rig["cam"]
    focus.location = pos_a
    focus.keyframe_insert(data_path="location", frame=int(f_inicio))
    focus.location = pos_b
    focus.keyframe_insert(data_path="location", frame=int(f_fin))
    _set_fcurve_interpolation(focus, "BEZIER")

    if fstop_ini is not None and fstop_fin is not None:
        cam.data.dof.aperture_fstop = float(fstop_ini)
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=int(f_inicio))
        cam.data.dof.aperture_fstop = float(fstop_fin)
        cam.data.dof.keyframe_insert(data_path="aperture_fstop", frame=int(f_fin))


def animar_target(
    rig: dict[str, Any],
    pos_a: tuple[float, float, float],
    pos_b: tuple[float, float, float],
    f_inicio: int,
    f_fin: int,
) -> None:
    """Desplaza el punto de mira del rig de cámara entre dos coordenadas 3D."""
    target = rig["target"]
    target.location = pos_a
    target.keyframe_insert(data_path="location", frame=int(f_inicio))
    target.location = pos_b
    target.keyframe_insert(data_path="location", frame=int(f_fin))
    _set_fcurve_interpolation(target, "BEZIER")


def crear_texto_3d_diegetico(
    texto: str,
    ubicacion: tuple[float, float, float] = (0.0, 0.0, 1.8),
    rotacion_deg: tuple[float, float, float] = (90.0, 0.0, 0.0),
    tamano: float = 0.34,
    extrusion: float = 0.022,
    bisel: float = 0.005,
    color: tuple[float, float, float] = (0.96, 0.89, 0.68),
    emision: float = 1.4,
    alineacion: str = "CENTER",
    fuente_ttf: str | Path | None = None,
    nombre: str = "Texto3D_Diegetico",
):
    """Crea tipografía 3D física biselada que vive dentro de la escena con luz y DOF reales."""
    bpy = _require_bpy()
    tdata = bpy.data.curves.new(name=f"{nombre}_Data", type="FONT")
    tdata.body = str(texto)
    tdata.size = float(tamano)
    tdata.extrude = float(extrusion)
    tdata.bevel_depth = float(bisel)
    tdata.bevel_resolution = 2
    tdata.align_x = alineacion
    tdata.align_y = "CENTER"
    tdata.space_line = 1.12

    if fuente_ttf:
        fpath = Path(fuente_ttf)
        if fpath.is_file():
            tdata.font = bpy.data.fonts.load(str(fpath), check_existing=True)

    tobj = bpy.data.objects.new(nombre, tdata)
    tobj.location = ubicacion
    tobj.rotation_euler = tuple(math.radians(a) for a in rotacion_deg)
    bpy.context.collection.objects.link(tobj)

    mat = bpy.data.materials.new(f"Mat_{nombre}")
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.28
        bsdf.inputs["Metallic"].default_value = 0.15
        if "Emission Color" in bsdf.inputs and emision > 0:
            bsdf.inputs["Emission Color"].default_value = (*color, 1.0)
            bsdf.inputs["Emission Strength"].default_value = float(emision)
    tobj.data.materials.append(mat)
    return tobj


def proyectar_punto_2d(
    scene,
    cam_obj,
    punto_3d: tuple[float, float, float],
    width: int = 1080,
    height: int = 1920,
) -> dict[str, Any]:
    """Proyecta un punto 3D a píxeles 2D de cámara para anclar UI táctica en HyperFrames."""
    from mathutils import Vector  # type: ignore
    from bpy_extras.object_utils import world_to_camera_view  # type: ignore

    co = world_to_camera_view(scene, cam_obj, Vector(punto_3d))
    return {
        "x_px": round(float(co.x) * width, 2),
        "y_px": round((1.0 - float(co.y)) * height, 2),
        "z_depth": round(float(co.z), 4),
        "visible": bool(0.0 <= co.x <= 1.0 and 0.0 <= co.y <= 1.0 and co.z > 0.0),
    }
