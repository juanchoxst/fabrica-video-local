# -*- coding: utf-8 -*-
"""Motor oficial de video 2.5D cinematográfico directo a MP4 (30 fps) en Blender 5.3.

Resuelve los pilares B2 (2.5D de Museo / Archivo CC0) y B3 (Ilustración Cinematográfica + 2.5D):
  - `--modo cine` (RECOMENDADO para B3 con personajes de cuerpo entero): conserva la obra
    íntegra sobre una malla 3D continua con ligera perspectiva arquitectónica (cero recortes
    Telea, cero halos en cabezas, cero pies patinando sobre el suelo), encuadre exacto por
    frustum sin amputar cielo ni pies, y acabado óptico 35 mm real (`acabado_cine.py`).
  - `--modo relieve` (B2 Museo CC0): monta pintura o grabado clásico sobre malla curva PBR
    con micro-relieve, foco direccional de galería y luz cálida controlada.
  - `--modo capas` (solo planos medios/bustos sin pies apoyados en el suelo): monta primer
    plano con alfa (`--sujeto`) + fondo reconstruido (`--fondo`) con separación moderada
    (`0.42 m` por defecto) calibrada por frustum para evitar halos y bordes fantasma.
  - Con `--solo-hero` exporta PNG fijo y genera automáticamente la hoja diagnóstica `1:1`
    (`<salida>_macro_qa.png`) para STOP GATE #3.

Uso desde consola:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" -b --python herramientas/escena_25d_cine.py -- `
    --modo cine --entrada obra_hero.jpg --movimiento respiracion --duracion 4.0 --salida clip_b3.mp4

  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" -b --python herramientas/escena_25d_cine.py -- `
    --modo relieve --entrada pintura.jpg --movimiento dolly_in --duracion 4.5 --salida clip_b2.mp4

  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" -b --python herramientas/escena_25d_cine.py -- `
    --modo capas --sujeto capa_sujeto.png --fondo capa_fondo.jpg --movimiento paneo_der --duracion 4.0 --salida busto.mp4
"""
from __future__ import annotations

import argparse
import math
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "herramientas") not in sys.path:
    sys.path.insert(0, str(ROOT / "herramientas"))

MODOS_VALIDOS = ("cine", "relieve", "capas")
MOVIMIENTOS_VALIDOS = (
    "respiracion",
    "dolly_in",
    "dolly_out",
    "paneo_izq",
    "paneo_der",
    "subida",
    "bajada",
    "arco_suave",
)
SENSOR_HEIGHT_MM = 24.0


def calcular_encuadre_frustum(
    img_w: int,
    img_h: int,
    out_w: int,
    out_h: int,
    altura_plano: float = 4.0,
    lente_mm: float = 42.0,
    overscan: float = 1.10,
) -> dict[str, float]:
    """Calcula distancia y márgenes exactos para que la cámara nunca recorte de más ni muestre bordes negros."""
    img_aspect = max(1, img_w) / max(1, img_h)
    out_aspect = max(1, out_w) / max(1, out_h)
    ancho_plano = altura_plano * img_aspect
    ov = max(1.02, float(overscan))

    vis_h_max = altura_plano / ov
    vis_w_max = ancho_plano / ov
    d_por_h = vis_h_max * (float(lente_mm) / SENSOR_HEIGHT_MM)
    d_por_w = (vis_w_max / out_aspect) * (float(lente_mm) / SENSOR_HEIGHT_MM)
    dist = min(d_por_h, d_por_w)

    vis_h = dist * (SENSOR_HEIGHT_MM / float(lente_mm))
    vis_w = vis_h * out_aspect
    margen_x = max(0.02, (ancho_plano - vis_w) * 0.5)
    margen_z = max(0.02, (altura_plano - vis_h) * 0.5)
    return {
        "ancho_plano": ancho_plano,
        "altura_plano": altura_plano,
        "dist": dist,
        "base_y": -dist,
        "vis_w": vis_w,
        "vis_h": vis_h,
        "margen_x": margen_x,
        "margen_z": margen_z,
    }


def _parse_args(argv: list[str] | None = None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Motor 2.5D Cinematográfico directo a MP4 (30 fps) en Blender 5.3.")
    ap.add_argument("--modo", choices=MODOS_VALIDOS, default="cine")
    ap.add_argument("--entrada", type=Path, help="Imagen única (modos cine/relieve o fallback de capas)")
    ap.add_argument("--sujeto", type=Path, help="PNG con alfa del primer plano (modo capas, solo planos medios/bustos)")
    ap.add_argument("--fondo", type=Path, help="JPG/PNG del fondo reconstruido (modo capas)")
    ap.add_argument("--salida", type=Path, required=True, help="Ruta de salida .mp4 (o .png si --solo-hero)")
    ap.add_argument("--solo-hero", action="store_true", help="Renderiza 1 fotograma PNG + hoja macro 1:1 para STOP GATE #3")
    ap.add_argument("--movimiento", choices=MOVIMIENTOS_VALIDOS, default="respiracion")
    ap.add_argument("--duracion", type=float, default=4.0, help="Duración del clip en segundos")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--formato", choices=("9x16", "16x9"), default="9x16")
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--samples", type=int, default=24, help="Muestras EEVEE (20-32 recomendado para video ágil)")
    ap.add_argument("--lente", type=float, default=None, help="Distancia focal en mm (auto por modo si se omite)")
    ap.add_argument("--overscan", type=float, default=1.10, help="Margen de encuadre para movimiento de cámara (1.06..1.18)")
    ap.add_argument("--profundidad-capas", type=float, default=0.42, help="Separación Y (m) entre sujeto y fondo en modo capas")
    ap.add_argument("--tinte-calido", type=float, default=0.22, help="Fuerza de tinte cálido de museo en modo relieve (0..0.6)")
    ap.add_argument("--polvo", type=int, default=None, help="Motas sutiles de polvo (defecto: 0 en cine/capas, 12 en relieve)")
    ap.add_argument("--con-haz", action="store_true", help="Añade haz de luz diagonal sutil (desactivado por defecto en cine)")
    ap.add_argument("--sin-optica-35mm", action="store_true", help="Desactiva el acabado óptico 35 mm (halation + grano fílmico)")
    ap.add_argument("--sin-macro-qa", action="store_true", help="No genera la hoja diagnóstica 1:1 al usar --solo-hero")
    ap.add_argument("--semilla", type=int, default=17)
    return ap.parse_args(argv)


if str(ROOT / "herramientas") not in sys.path:
    sys.path.insert(0, str(ROOT / "herramientas"))
from _entorno import buscar_python_vision as _buscar_python_vision


def _ejecutar_acabado_cine(args_cli: list[str]) -> bool:
    vpy = _buscar_python_vision()
    script = ROOT / "herramientas" / "acabado_cine.py"
    if not vpy or not script.is_file():
        return False
    res = subprocess.run([str(vpy), str(script), *args_cli], check=False)
    return res.returncode == 0


def _crear_polvo_animado(n_motas: int, frames: int, base_y: float, seed: int = 17, alpha: float = 0.11):
    """Crea motas microscópicas y cálidas lejos de la lente (jamás bolas blancas de bokeh sobre el rostro)."""
    import bpy  # type: ignore

    if n_motas <= 0:
        return []
    rng = random.Random(seed)
    mat = bpy.data.materials.new("MatPolvo25DCine")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.86, 0.58, 1.0)
    em.inputs["Strength"].default_value = 0.95

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.55
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv.inputs[1])

    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = alpha
    nt.links.new(inv.outputs["Value"], mul.inputs[0])

    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mul.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"

    # Mantener las motas cerca del plano focal (nunca pegadas a la cámara)
    y_min = max(base_y * 0.30, -1.25)
    y_max = -0.18
    creados = []
    for i in range(n_motas):
        x0 = rng.uniform(-1.15, 1.15)
        y0 = rng.uniform(y_min, y_max)
        z0 = rng.uniform(-1.45, 1.45)
        r = rng.uniform(0.0018, 0.0038)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=6, radius=r, location=(x0, y0, z0))
        p = bpy.context.active_object
        p.name = f"Polvo25D_{i:02d}"
        for poly in p.data.polygons:
            poly.use_smooth = True
        if hasattr(p, "visible_shadow"):
            p.visible_shadow = False
        p.data.materials.append(mat)

        dx = rng.uniform(-0.12, 0.12)
        dy = rng.uniform(-0.04, 0.04)
        dz = rng.uniform(0.04, 0.16)
        p.location = (x0, y0, z0)
        p.keyframe_insert(data_path="location", frame=1)
        p.location = (x0 + dx, y0 + dy, z0 + dz)
        p.keyframe_insert(data_path="location", frame=max(2, frames))
        creados.append(p)
    return creados


def _crear_haz_luz(loc, rot_deg, scale, frames: int, alpha: float = 0.06):
    import bpy  # type: ignore

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc)
    pl = bpy.context.active_object
    pl.name = "HazLuz25D"
    pl.scale = scale
    pl.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if hasattr(pl, "visible_shadow"):
        pl.visible_shadow = False

    mat = bpy.data.materials.new("MatHazLuz25D")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.84, 0.52, 1.0)
    em.inputs["Strength"].default_value = 1.35
    mix = nt.nodes.new("ShaderNodeMixShader")

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    rx = nt.nodes.new("ShaderNodeValToRGB")
    rx.color_ramp.elements[0].position = 0.08
    rx.color_ramp.elements[0].color = (0, 0, 0, 1)
    emid = rx.color_ramp.elements.new(0.5)
    emid.color = (1, 1, 1, 1)
    rx.color_ramp.elements[2].position = 0.92
    rx.color_ramp.elements[2].color = (0, 0, 0, 1)
    nt.links.new(sep.outputs["X"], rx.inputs["Fac"])

    ry = nt.nodes.new("ShaderNodeValToRGB")
    ry.color_ramp.elements[0].position = 0.0
    ry.color_ramp.elements[0].color = (0, 0, 0, 1)
    ry.color_ramp.elements[1].position = 0.95
    ry.color_ramp.elements[1].color = (1, 1, 1, 1)
    nt.links.new(sep.outputs["Y"], ry.inputs["Fac"])

    m1 = nt.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    nt.links.new(rx.outputs["Color"], m1.inputs[0])
    nt.links.new(ry.outputs["Color"], m1.inputs[1])

    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    m2.inputs[1].default_value = alpha
    nt.links.new(m1.outputs["Value"], m2.inputs[0])

    nt.links.new(m2.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    pl.data.materials.append(mat)

    pl.location = loc
    pl.keyframe_insert(data_path="location", frame=1)
    pl.location = (loc[0] + 0.10, loc[1], loc[2] - 0.04)
    pl.keyframe_insert(data_path="location", frame=max(2, frames))
    return pl


def _animar_camara(cam, target, movimiento: str, frames: int, enc: dict[str, float], usar_dof: bool = False):
    """Anima la cámara respetando los márgenes reales del frustum (0 cortes negros, movimiento orgánico)."""
    con = cam.constraints.new(type="TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    base_y = enc["base_y"]
    dist = enc["dist"]
    # Limitar desplazamientos al margen disponible para jamás exponer bordes vacíos
    mx = min(0.32, enc["margen_x"] * 0.72)
    mz = min(0.28, enc["margen_z"] * 0.72)
    dolly_adv = dist * 0.095  # empuje cinematográfico ~9.5 % (firme y legible sin mutilar el encuadre)

    trayectorias = {
        "respiracion": (
            (-mx * 0.55, base_y, mz * 0.28),
            (mx * 0.55, base_y + dolly_adv * 0.85, -mz * 0.22),
        ),
        "dolly_in": (
            (-mx * 0.30, base_y, mz * 0.15),
            (mx * 0.25, base_y + dolly_adv * 1.15, -mz * 0.12),
        ),
        "dolly_out": (
            (mx * 0.25, base_y + dolly_adv * 1.10, -mz * 0.12),
            (-mx * 0.30, base_y, mz * 0.15),
        ),
        "paneo_der": (
            (-mx * 0.90, base_y + dolly_adv * 0.30, mz * 0.10),
            (mx * 0.90, base_y + dolly_adv * 0.45, -mz * 0.10),
        ),
        "paneo_izq": (
            (mx * 0.90, base_y + dolly_adv * 0.30, mz * 0.10),
            (-mx * 0.90, base_y + dolly_adv * 0.45, -mz * 0.10),
        ),
        "subida": (
            (-mx * 0.20, base_y + dolly_adv * 0.30, -mz * 0.90),
            (mx * 0.20, base_y + dolly_adv * 0.45, mz * 0.90),
        ),
        "bajada": (
            (mx * 0.20, base_y + dolly_adv * 0.30, mz * 0.90),
            (-mx * 0.20, base_y + dolly_adv * 0.45, -mz * 0.90),
        ),
        "arco_suave": (
            (-mx * 0.80, base_y + dolly_adv * 0.15, -mz * 0.25),
            (mx * 0.80, base_y + dolly_adv * 0.75, mz * 0.25),
        ),
    }
    p0, p1 = trayectorias[movimiento]
    # Punto intermedio con leve arco para evitar sensación mecánica lineal
    mid_f = max(2, frames // 2)
    pm = (
        (p0[0] + p1[0]) * 0.5,
        (p0[1] + p1[1]) * 0.5 + dolly_adv * 0.06,
        (p0[2] + p1[2]) * 0.5 + mz * 0.08,
    )
    cam.location = p0
    cam.keyframe_insert(data_path="location", frame=1)
    if frames >= 12:
        cam.location = pm
        cam.keyframe_insert(data_path="location", frame=mid_f)
    cam.location = p1
    cam.keyframe_insert(data_path="location", frame=max(2, frames))

    # Seguimiento muy suave del punto de mira para paralaje natural sin descentrar rostros
    target.location = (p0[0] * 0.25, 0.0, p0[2] * 0.25)
    target.keyframe_insert(data_path="location", frame=1)
    target.location = (p1[0] * 0.25, 0.0, p1[2] * 0.25)
    target.keyframe_insert(data_path="location", frame=max(2, frames))

    cam.data.dof.use_dof = bool(usar_dof)
    if usar_dof:
        cam.data.dof.focus_object = target


def _construir_modo_cine(
    ruta_img: Path,
    out_w: int,
    out_h: int,
    lente_mm: float,
    overscan: float,
    frames: int,
    con_haz: bool,
):
    """Malla 3D continua sin recortes ni Telea: conserva la pintura fiel y los pies pegados al suelo."""
    import bpy  # type: ignore

    img = bpy.data.images.load(str(ruta_img.resolve()), check_existing=False)
    enc = calcular_encuadre_frustum(
        img.size[0], img.size[1], out_w, out_h, altura_plano=4.0, lente_mm=lente_mm, overscan=overscan
    )
    ancho, altura = enc["ancho_plano"], enc["altura_plano"]

    bpy.ops.mesh.primitive_grid_add(x_subdivisions=48, y_subdivisions=48, size=1.0, location=(0.0, 0.0, 0.0))
    canvas = bpy.context.active_object
    canvas.name = "LienzoCine25D"
    for v in canvas.data.vertices:
        ux = v.co.x * 2.0  # -1..+1
        uy = v.co.y * 2.0  # -1..+1 (en local antes de rotar 90° en X: +y sube hacia +Z)
        # Curvatura arquitectónica continua: suelo inferior se adelanta suave, cielo/arcos retroceden
        curva_h = 0.09 * (ux ** 2)
        persp_suelo = -0.14 * (max(0.0, -uy) ** 1.55) + 0.08 * (max(0.0, uy) ** 1.40)
        v.co.x = v.co.x * ancho
        v.co.y = v.co.y * altura
        v.co.z = -(curva_h + persp_suelo)
    canvas.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    for p in canvas.data.polygons:
        p.use_smooth = True

    mat = bpy.data.materials.new("MatCinePinturaFiel")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.90
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.08

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"

    # Respeta el color y contraste originales de la obra pintada (88 % fidelidad + 12 % respuesta lumínica)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.88
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    canvas.data.materials.append(mat)

    # Luz rasante muy sutil que respira con el plano sin lavar negros ni quemar luces
    bpy.ops.object.light_add(type="AREA", location=(1.35, enc["base_y"] * 0.65, 1.85))
    key = bpy.context.active_object
    key.data.energy = 75.0
    key.data.color = (1.0, 0.90, 0.74)
    key.data.size = 2.6
    key.rotation_euler = (math.radians(68), 0.0, math.radians(18))

    if con_haz:
        _crear_haz_luz((0.38, -0.45, 0.68), (90, 0, 22), (1.05, 3.4, 1.0), frames, alpha=0.055)
    return enc


def _construir_modo_relieve(
    ruta_img: Path,
    tinte_calido: float,
    out_w: int,
    out_h: int,
    lente_mm: float,
    overscan: float,
    frames: int,
    con_haz: bool,
):
    import bpy  # type: ignore

    img = bpy.data.images.load(str(ruta_img.resolve()), check_existing=False)
    enc = calcular_encuadre_frustum(
        img.size[0], img.size[1], out_w, out_h, altura_plano=4.10, lente_mm=lente_mm, overscan=overscan
    )
    ancho, altura = enc["ancho_plano"], enc["altura_plano"]

    bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=64, size=1.0, location=(0.0, 0.0, 0.0))
    canvas = bpy.context.active_object
    canvas.name = "LienzoRelieve25D"
    for v in canvas.data.vertices:
        nx = v.co.x * ancho
        ny = v.co.y * altura
        curva = 0.18 * (v.co.x ** 2) + 0.06 * (v.co.y ** 2)
        v.co.x = nx
        v.co.y = ny
        v.co.z = -curva
    canvas.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    for p in canvas.data.polygons:
        p.use_smooth = True

    mat = bpy.data.materials.new("MatRelieveMuseo")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.80
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"

    bc = nt.nodes.new("ShaderNodeBrightContrast")
    bc.inputs["Bright"].default_value = -0.01
    bc.inputs["Contrast"].default_value = 0.08
    nt.links.new(tex.outputs["Color"], bc.inputs["Color"])

    color_out = bc.outputs["Color"]
    if tinte_calido > 0.0:
        mix_w = nt.nodes.new("ShaderNodeMix")
        mix_w.data_type = "RGBA"
        mix_w.blend_type = "MULTIPLY"
        mix_w.inputs["Factor"].default_value = min(0.6, max(0.0, tinte_calido))
        mix_w.inputs["B"].default_value = (1.0, 0.87, 0.64, 1.0)
        nt.links.new(color_out, mix_w.inputs["A"])
        color_out = mix_w.outputs["Result"]

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.14
    bump.inputs["Distance"].default_value = 0.012
    nt.links.new(tex.outputs["Color"], bump.inputs["Height"])

    nt.links.new(color_out, bsdf.inputs["Base Color"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(color_out, bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.24
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    canvas.data.materials.append(mat)

    bpy.ops.object.light_add(type="SPOT", location=(-1.1, enc["base_y"] * 0.72, 1.85))
    key = bpy.context.active_object
    key.data.energy = 680.0
    key.data.color = (1.0, 0.86, 0.62)
    key.data.spot_size = math.radians(60)
    key.data.spot_blend = 0.76
    key.rotation_euler = (math.radians(66), math.radians(-10), math.radians(-15))

    bpy.ops.object.light_add(type="AREA", location=(1.6, enc["base_y"] * 0.68, -0.5))
    fill = bpy.context.active_object
    fill.data.energy = 120.0
    fill.data.color = (0.68, 0.76, 0.90)
    fill.data.size = 2.8
    fill.rotation_euler = (math.radians(92), 0.0, math.radians(24))

    if con_haz:
        _crear_haz_luz((-0.48, -0.65, 0.78), (90, 0, -24), (1.25, 3.5, 1.0), frames, alpha=0.065)
    return enc


def _construir_modo_capas(
    sujeto_path: Path | None,
    fondo_path: Path | None,
    entrada_path: Path | None,
    out_w: int,
    out_h: int,
    lente_mm: float,
    overscan: float,
    profundidad_capas: float,
    frames: int,
    con_haz: bool,
):
    """Separa primer plano y fondo con profundidad moderada calibrada por frustum (ideal para bustos/planos medios)."""
    import bpy  # type: ignore

    def _plano(nombre: str, img, y_pos: float, altura: float, alfa: bool, em: float):
        aspect = img.size[0] / max(1, img.size[1])
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, y_pos, 0.0))
        pl = bpy.context.active_object
        pl.name = nombre
        pl.scale = (altura * aspect, altura, 1.0)
        pl.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        if hasattr(pl, "visible_shadow"):
            pl.visible_shadow = False
        mat = bpy.data.materials.new(f"Mat_{nombre}")
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.92
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.06
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.extension = "CLIP" if alfa else "EXTEND"
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if alfa:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
            if hasattr(mat, "surface_render_method"):
                mat.surface_render_method = "BLENDED"
        if "Emission Color" in bsdf.inputs:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = em
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        pl.data.materials.append(mat)
        return pl

    if sujeto_path and fondo_path and sujeto_path.is_file() and fondo_path.is_file():
        img_s = bpy.data.images.load(str(sujeto_path.resolve()), check_existing=False)
        img_f = bpy.data.images.load(str(fondo_path.resolve()), check_existing=False)
        enc = calcular_encuadre_frustum(
            img_s.size[0], img_s.size[1], out_w, out_h, altura_plano=4.0, lente_mm=lente_mm, overscan=overscan
        )
        sep_y = max(0.15, min(0.85, float(profundidad_capas)))
        # Escala proyectiva exacta del fondo para coincidir con el sujeto en el centro sin desfase
        escala_fondo = ((enc["dist"] + sep_y) / max(enc["dist"], 0.5)) * 1.025
        _plano("Fondo25D", img_f, y_pos=sep_y, altura=4.0 * escala_fondo, alfa=False, em=0.82)
        _plano("Sujeto25D", img_s, y_pos=0.0, altura=4.0, alfa=True, em=0.86)
    elif entrada_path and entrada_path.is_file():
        img_e = bpy.data.images.load(str(entrada_path.resolve()), check_existing=False)
        enc = calcular_encuadre_frustum(
            img_e.size[0], img_e.size[1], out_w, out_h, altura_plano=4.0, lente_mm=lente_mm, overscan=overscan
        )
        _plano("Obra25D", img_e, y_pos=0.0, altura=4.0, alfa=False, em=0.86)
    else:
        raise FileNotFoundError("En modo capas debes indicar (--sujeto y --fondo) o --entrada.")

    bpy.ops.object.light_add(type="AREA", location=(1.3, enc["base_y"] * 0.68, 1.9))
    key = bpy.context.active_object
    key.data.energy = 85.0
    key.data.color = (1.0, 0.90, 0.74)
    key.data.size = 2.6
    key.rotation_euler = (math.radians(66), 0.0, math.radians(18))

    if con_haz:
        _crear_haz_luz((0.42, -0.45, 0.68), (90, 0, 22), (1.05, 3.4, 1.0), frames, alpha=0.055)
    return enc


def renderizar_escena_25d(
    salida: Path,
    modo: str = "cine",
    entrada: Path | None = None,
    sujeto: Path | None = None,
    fondo: Path | None = None,
    movimiento: str = "respiracion",
    duracion: float = 4.0,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    samples: int = 24,
    lente: float | None = None,
    overscan: float = 1.10,
    profundidad_capas: float = 0.42,
    tinte_calido: float = 0.22,
    polvo: int | None = None,
    con_haz: bool = False,
    optica_35mm: bool = True,
    macro_qa: bool = True,
    semilla: int = 17,
    solo_hero: bool = False,
) -> Path:
    import bpy  # type: ignore
    from blender_mp4_helper import configurar_eevee_mp4

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    frames = max(2, int(round(duracion * fps)))

    world = bpy.data.worlds.new("World25DCine")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.04, 0.032, 0.025, 1.0)
        bg.inputs["Strength"].default_value = 0.20

    lente_mm = float(lente or (42.0 if modo in ("cine", "capas") else 40.0))
    n_polvo = int(polvo) if polvo is not None else (12 if modo == "relieve" else 0)

    if modo == "cine":
        if not entrada or not entrada.is_file():
            raise FileNotFoundError(f"Imagen no encontrada para modo cine: {entrada}")
        enc = _construir_modo_cine(entrada, width, height, lente_mm, overscan, frames, con_haz)
        usar_dof = False
        fstop = 5.6
    elif modo == "relieve":
        if not entrada or not entrada.is_file():
            raise FileNotFoundError(f"Imagen no encontrada para modo relieve: {entrada}")
        enc = _construir_modo_relieve(entrada, tinte_calido, width, height, lente_mm, overscan, frames, con_haz)
        usar_dof = True
        fstop = 4.5
    else:
        enc = _construir_modo_capas(
            sujeto, fondo, entrada, width, height, lente_mm, overscan, profundidad_capas, frames, con_haz
        )
        usar_dof = True
        fstop = 4.8

    _crear_polvo_animado(n_polvo, frames, base_y=enc["base_y"], seed=semilla, alpha=0.11)

    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0.0, 0.0, 0.0))
    target = bpy.context.active_object
    target.name = "Target25D"

    bpy.ops.object.camera_add(location=(0.0, enc["base_y"], 0.0))
    cam = bpy.context.active_object
    cam.name = "Cam25DCine"
    cam.data.sensor_fit = "VERTICAL"
    cam.data.sensor_height = SENSOR_HEIGHT_MM
    cam.data.lens = lente_mm
    cam.data.dof.aperture_fstop = fstop
    _animar_camara(cam, target, movimiento, frames, enc, usar_dof=usar_dof)
    scene.camera = cam

    salida = Path(salida).resolve()
    salida.parent.mkdir(parents=True, exist_ok=True)

    # En cine/capas preservamos el grading pintado original ('Standard') y aplicamos el acabado 35 mm real después
    view_tf = "AgX" if modo == "relieve" else "Standard"
    view_look = "AgX - Base Contrast" if modo == "relieve" else "None"

    if solo_hero:
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = max(samples, 28)
        try:
            scene.view_settings.view_transform = view_tf
            scene.view_settings.look = view_look
        except Exception:
            pass
        scene.frame_set(max(1, frames // 2))
        scene.render.filepath = str(salida)
        bpy.ops.render.render(write_still=True)
        if optica_35mm:
            _ejecutar_acabado_cine(["--imagen", str(salida), "--salida", str(salida), "--semilla", str(semilla)])
        if macro_qa:
            _ejecutar_acabado_cine(["--macro-qa", str(salida)])
    else:
        scene.frame_start = 1
        scene.frame_end = frames
        configurar_eevee_mp4(
            scene,
            str(salida),
            width=width,
            height=height,
            fps=fps,
            samples=samples,
            raytracing=(modo == "relieve"),
        )
        try:
            scene.view_settings.view_transform = view_tf
            scene.view_settings.look = view_look
        except Exception:
            pass
        bpy.ops.render.render(animation=True)
        if optica_35mm:
            _ejecutar_acabado_cine(["--video", str(salida), "--salida", str(salida), "--semilla", str(semilla)])

    print(
        f"[2.5D CINE OK] {salida} ({modo} · {movimiento} · {width}x{height} · "
        f"{'PNG' if solo_hero else f'{duracion:.1f}s @ {fps}fps'} · 35mm={'ON' if optica_35mm else 'OFF'})"
    )
    return salida


def main() -> int:
    a = _parse_args()
    w = a.width or (1080 if a.formato == "9x16" else 1920)
    h = a.height or (1920 if a.formato == "9x16" else 1080)
    renderizar_escena_25d(
        salida=a.salida,
        modo=a.modo,
        entrada=a.entrada,
        sujeto=a.sujeto,
        fondo=a.fondo,
        movimiento=a.movimiento,
        duracion=a.duracion,
        fps=a.fps,
        width=w,
        height=h,
        samples=a.samples,
        lente=a.lente,
        overscan=a.overscan,
        profundidad_capas=a.profundidad_capas,
        tinte_calido=a.tinte_calido,
        polvo=a.polvo,
        con_haz=a.con_haz,
        optica_35mm=not a.sin_optica_35mm,
        macro_qa=not a.sin_macro_qa,
        semilla=a.semilla,
        solo_hero=a.solo_hero,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
