"""Compresor FFmpeg en una sola pasada: recorte, -14 LUFS (2 pasadas), HEVC/H264 NVENC+CPU y overlays."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

_HERR_DIR = Path(__file__).resolve().parents[1]
if str(_HERR_DIR) not in sys.path:
    sys.path.insert(0, str(_HERR_DIR))
from _entorno import find_ffmpeg, probe_media  # noqa: E402
from _gpu_guard import GuardiaTermica, TurnoGPU  # noqa: E402
from .fechas import formatear_fecha_display  # noqa: E402

PERFILES_COMPRESION: dict[str, dict[str, Any]] = {
    "ligero_hevc": {
        "max_w": 1920,
        "max_h": 1080,
        "fps_max": 30,
        "nvenc_codec": "hevc_nvenc",
        "nvenc_args": [
            "-preset", "p5",
            "-tune", "hq",
            "-rc", "vbr",
            "-cq", "28",
            "-b:v", "0",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
            "-spatial-aq", "1",
            "-temporal-aq", "1",
            "-rc-lookahead", "24",
            "-bf", "3",
            "-tag:v", "hvc1",
        ],
        "cpu_codec": "libx265",
        "cpu_args": [
            "-preset", "medium",
            "-crf", "27",
            "-maxrate", "3000k",
            "-bufsize", "6000k",
            "-tag:v", "hvc1",
        ],
    },
    "compatible_h264": {
        "max_w": 1920,
        "max_h": 1080,
        "fps_max": 30,
        "nvenc_codec": "h264_nvenc",
        "nvenc_args": [
            "-preset", "p5",
            "-tune", "hq",
            "-rc", "vbr",
            "-cq", "26",
            "-b:v", "0",
            "-maxrate", "3800k",
            "-bufsize", "7600k",
            "-spatial-aq", "1",
            "-temporal-aq", "1",
            "-rc-lookahead", "24",
            "-bf", "3",
            "-profile:v", "high",
        ],
        "cpu_codec": "libx264",
        "cpu_args": [
            "-preset", "medium",
            "-crf", "24",
            "-maxrate", "3800k",
            "-bufsize", "7600k",
            "-profile:v", "high",
        ],
    },
    "ultra_ligero": {
        "max_w": 1280,
        "max_h": 720,
        "fps_max": 30,
        "nvenc_codec": "hevc_nvenc",
        "nvenc_args": [
            "-preset", "p5",
            "-tune", "hq",
            "-rc", "vbr",
            "-cq", "30",
            "-b:v", "0",
            "-maxrate", "1600k",
            "-bufsize", "3200k",
            "-spatial-aq", "1",
            "-temporal-aq", "1",
            "-rc-lookahead", "24",
            "-bf", "3",
            "-tag:v", "hvc1",
        ],
        "cpu_codec": "libx265",
        "cpu_args": [
            "-preset", "fast",
            "-crf", "29",
            "-maxrate", "1600k",
            "-bufsize", "3200k",
            "-tag:v", "hvc1",
        ],
    },
}

_CACHE_NVENC: dict[str, bool] = {}


@dataclass(frozen=True)
class ResultadoRender:
    ruta_salida: Path
    tamano_bytes: int
    duracion_s: float
    codec_usado: str
    perfil: str
    loudnorm_dos_pasadas: bool


def detectar_nvenc_disponible(codec: str = "hevc_nvenc") -> bool:
    """Comprueba en hardware real si FFmpeg puede codificar con `hevc_nvenc`/`h264_nvenc`."""
    if codec in _CACHE_NVENC:
        return _CACHE_NVENC[codec]
    try:
        ffmpeg = find_ffmpeg()
        proc = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x144:r=30:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                codec,
                "-rc",
                "vbr",
                "-cq",
                "28",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=10,
            check=False,
        )
        ok = proc.returncode == 0
    except Exception:
        ok = False
    _CACHE_NVENC[codec] = ok
    return ok


def calcular_dimensiones_salida(src_w: int, src_h: int, max_w: int, max_h: int) -> tuple[int, int]:
    """Calcula resolución par de salida respetando relación de aspecto sin escalar hacia arriba."""
    w = max(2, int(src_w or max_w))
    h = max(2, int(src_h or max_h))
    escala = min(1.0, max_w / w, max_h / h)
    nw = max(2, int(round(w * escala)) & ~1)
    nh = max(2, int(round(h * escala)) & ~1)
    return nw, nh


def escapar_drawtext(texto: str) -> str:
    """Escape seguro de texto para `drawtext` de FFmpeg en Windows y Linux."""
    limpio = (texto or "").replace("\r", " ").replace("\n", " ").strip()
    # Reemplazar comilla simple recta por tipográfica evita rupturas del parser filtergraph
    limpio = limpio.replace("'", "\u2019")
    limpio = limpio.replace("\\", "\\\\")
    limpio = limpio.replace(":", "\\:")
    limpio = limpio.replace("%", "\\%")
    limpio = limpio.replace(",", "\\,")
    limpio = limpio.replace(";", "\\;")
    limpio = limpio.replace("[", "\\[").replace("]", "\\]")
    return limpio


def escapar_ruta_filtro(ruta: str | Path) -> str:
    """Escapa rutas de fuente Windows (`C:/Windows/Fonts/...`) para parámetros de filtro FFmpeg."""
    s = str(Path(ruta).resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def localizar_fuente_overlay(fuente_cfg: str = "") -> Path | None:
    """Encuentra una fuente TTF legible del sistema o configurada para `drawtext`."""
    if fuente_cfg:
        p = Path(fuente_cfg)
        if p.is_file():
            return p
    candidatos: list[Path] = []
    windir = os.environ.get("WINDIR", "")
    if windir:
        fonts = Path(windir) / "Fonts"
        candidatos.extend([fonts / "segoeuib.ttf", fonts / "segoeui.ttf", fonts / "arialbd.ttf", fonts / "arial.ttf"])
    candidatos.extend(
        [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]
    )
    for cand in candidatos:
        if cand.is_file():
            return cand
    return None


def _parsear_json_loudnorm(stderr_txt: str) -> dict[str, str] | None:
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_txt, flags=re.DOTALL)
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
    except json.JSONDecodeError:
        return None
    claves = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    resultado: dict[str, str] = {}
    for k in claves:
        raw = str(data.get(k, "")).strip()
        try:
            val = float(raw)
        except ValueError:
            return None
        if not math.isfinite(val):
            return None
        resultado[k] = raw
    return resultado


def medir_audio_pasada1(
    ruta_origen: str | Path,
    inicio_s: float,
    duracion_s: float,
    *,
    lufs: float = -14.0,
    tp: float = -1.5,
    lra: float = 11.0,
) -> dict[str, str] | None:
    """Pasada 1 de audio sobre el segmento recortado (sin escribir archivos temporales)."""
    ffmpeg = find_ffmpeg()
    cadena_p1 = (
        "highpass=f=80,"
        "acompressor=threshold=-20dB:ratio=2.8:attack=15:release=180:makeup=2,"
        f"loudnorm=I={lufs:.1f}:TP={tp:.1f}:LRA={lra:.1f}:print_format=json"
    )
    proc = subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-ss",
            f"{max(0.0, inicio_s):.3f}",
            "-t",
            f"{max(0.5, duracion_s):.3f}",
            "-i",
            str(ruta_origen),
            "-vn",
            "-af",
            cadena_p1,
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=False,
    )
    return _parsear_json_loudnorm(proc.stderr or "")


def construir_cadena_audio_voz(
    medicion: dict[str, str] | None,
    *,
    lufs: float = -14.0,
    tp: float = -1.5,
    lra: float = 11.0,
) -> str:
    """Construye la cadena de filtrado vocal de la pasada 2 (`-14.0 LUFS / -1.5 dBTP`)."""
    base = "highpass=f=80,acompressor=threshold=-20dB:ratio=2.8:attack=15:release=180:makeup=2"
    if medicion:
        ln = (
            f"loudnorm=I={lufs:.1f}:TP={tp:.1f}:LRA={lra:.1f}"
            f":measured_I={medicion['input_i']}"
            f":measured_TP={medicion['input_tp']}"
            f":measured_LRA={medicion['input_lra']}"
            f":measured_thresh={medicion['input_thresh']}"
            f":offset={medicion['target_offset']}"
            ":linear=true"
        )
    else:
        ln = f"loudnorm=I={lufs:.1f}:TP={tp:.1f}:LRA={lra:.1f}"
    return f"{base},{ln},aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS"


def _coordenadas_logo(posicion: str, margen: int = 28) -> str:
    pos = (posicion or "top-right").strip().lower()
    if pos == "top-left":
        return f"{margen}:{margen}"
    if pos == "bottom-left":
        return f"{margen}:H-h-{margen}"
    if pos == "bottom-right":
        return f"W-w-{margen}:H-h-{margen}"
    return f"W-w-{margen}:{margen}"


def construir_comando_render(
    *,
    ruta_origen: Path,
    ruta_tmp_salida: Path,
    inicio_s: float,
    duracion_s: float,
    info_origen: dict[str, Any],
    medicion_audio: dict[str, str] | None,
    render_cfg: dict[str, Any],
    titulo_overlay: str = "",
    predicador_overlay: str = "",
    fecha_iso: str = "",
    formato_fecha: str = "YYYY-MM-DD",
    perfil_override: str | None = None,
    forzar_cpu: bool = False,
) -> tuple[list[str], str]:
    """Ensambla el comando FFmpeg completo en una sola pasada y devuelve `(cmd, codec_usado)`."""
    ffmpeg = find_ffmpeg()
    perfil_nombre = perfil_override or str(render_cfg.get("perfil") or "ligero_hevc")
    if perfil_nombre not in PERFILES_COMPRESION:
        raise ValueError(f"Perfil de compresión desconocido: {perfil_nombre!r}. Usa: {list(PERFILES_COMPRESION)}")
    perfil = PERFILES_COMPRESION[perfil_nombre]

    usar_cpu = bool(forzar_cpu or render_cfg.get("forzar_cpu", False))
    nvenc_codec = perfil["nvenc_codec"]
    if not usar_cpu and detectar_nvenc_disponible(nvenc_codec):
        codec_usado = nvenc_codec
        video_enc_args = ["-c:v", nvenc_codec, *perfil["nvenc_args"]]
    else:
        codec_usado = perfil["cpu_codec"]
        video_enc_args = ["-c:v", perfil["cpu_codec"], *perfil["cpu_args"]]

    fps_max = int(render_cfg.get("fps_max") or perfil["fps_max"])
    src_fps = float(info_origen.get("fps") or fps_max)
    fps_out = min(fps_max, max(15, int(round(src_fps)))) if src_fps > 0 else fps_max

    target_w, target_h = calcular_dimensiones_salida(
        int(info_origen.get("width") or perfil["max_w"]),
        int(info_origen.get("height") or perfil["max_h"]),
        int(perfil["max_w"]),
        int(perfil["max_h"]),
    )

    lufs = float(render_cfg.get("audio_lufs", -14.0))
    tp = float(render_cfg.get("audio_tp", -1.5))
    lra = float(render_cfg.get("audio_lra", 11.0))
    audio_bitrate = str(render_cfg.get("audio_bitrate") or "128k")

    # Recolectar entradas opcionales
    intro_p = Path(render_cfg["intro_video"]) if render_cfg.get("intro_video") else None
    if intro_p and not intro_p.is_file():
        intro_p = None
    cierre_p = Path(render_cfg["cierre_video"]) if render_cfg.get("cierre_video") else None
    if cierre_p and not cierre_p.is_file():
        cierre_p = None
    logo_p = Path(render_cfg["logo_png"]) if render_cfg.get("logo_png") else None
    if logo_p and not logo_p.is_file():
        logo_p = None

    cmd: list[str] = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error"]
    # Input 0: segmento principal de la prédica
    cmd.extend(["-ss", f"{max(0.0, inicio_s):.3f}", "-t", f"{max(0.5, duracion_s):.3f}", "-i", str(ruta_origen)])
    next_idx = 1

    idx_intro: int | None = None
    info_intro: dict[str, Any] | None = None
    if intro_p is not None:
        info_intro = probe_media(intro_p)
        cmd.extend(["-i", str(intro_p)])
        idx_intro = next_idx
        next_idx += 1

    idx_cierre: int | None = None
    info_cierre: dict[str, Any] | None = None
    if cierre_p is not None:
        info_cierre = probe_media(cierre_p)
        cmd.extend(["-i", str(cierre_p)])
        idx_cierre = next_idx
        next_idx += 1

    idx_logo: int | None = None
    if logo_p is not None:
        cmd.extend(["-i", str(logo_p)])
        idx_logo = next_idx
        next_idx += 1

    filtros: list[str] = []

    # 1. Vídeo principal normalizado
    filtros.append(
        f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
        f"fps={fps_out},setsar=1,format=yuv420p,setpts=PTS-STARTPTS[v_main0]"
    )
    v_cur = "v_main0"

    # 2. Logo PNG opcional en esquina
    if idx_logo is not None:
        logo_w = max(40, min(target_w // 3, int(render_cfg.get("logo_ancho_px", 140))))
        opac = max(0.05, min(1.0, float(render_cfg.get("logo_opacidad", 0.75))))
        coords = _coordenadas_logo(str(render_cfg.get("logo_posicion") or "top-right"))
        filtros.append(f"[{idx_logo}:v]scale={logo_w}:-1,format=rgba,colorchannelmixer=aa={opac:.2f}[logo_s]")
        filtros.append(f"[{v_cur}][logo_s]overlay={coords}:format=auto,format=yuv420p[v_main1]")
        v_cur = "v_main1"

    # 3. Overlays de texto nativos (lower-third y/o fecha discreta)
    fuente_p = localizar_fuente_overlay(str(render_cfg.get("fuente_overlay") or ""))
    font_opt = f"fontfile='{escapar_ruta_filtro(fuente_p)}':" if fuente_p is not None else ""
    draw_ops: list[str] = []

    fecha_txt = formatear_fecha_display(fecha_iso, formato_fecha) if fecha_iso else ""
    if render_cfg.get("lower_third_activo") and (titulo_overlay or predicador_overlay or fecha_txt):
        t0 = max(0.5, float(render_cfg.get("lower_third_inicio_s", 4.0)))
        dur_lt = max(2.0, float(render_cfg.get("lower_third_duracion_s", 7.0)))
        t1 = min(max(t0 + 1.0, duracion_s - 0.5), t0 + dur_lt)
        if t1 > t0:
            en = f"between(t,{t0:.2f},{t1:.2f})"
            box_h = max(72, int(target_h * 0.11))
            box_w = min(target_w - 80, max(420, int(target_w * 0.55)))
            box_x = 40
            box_y = target_h - box_h - 48
            fs_tit = max(18, int(target_h * 0.028))
            fs_sub = max(14, int(target_h * 0.020))

            draw_ops.append(
                f"drawbox=x={box_x}:y={box_y}:w={box_w}:h={box_h}:color=black@0.72:t=fill:enable='{en}'"
            )
            draw_ops.append(
                f"drawbox=x={box_x}:y={box_y}:w=8:h={box_h}:color=#D97706@0.95:t=fill:enable='{en}'"
            )

            linea1 = escapar_drawtext((titulo_overlay or "Predicación")[:62])
            partes_sub = [p for p in (predicador_overlay.strip(), fecha_txt) if p]
            linea2 = escapar_drawtext(" · ".join(partes_sub)[:72])
            draw_ops.append(
                f"drawtext={font_opt}text='{linea1}':x={box_x + 24}:y={box_y + int(box_h * 0.16)}"
                f":fontsize={fs_tit}:fontcolor=white:enable='{en}'"
            )
            if linea2:
                draw_ops.append(
                    f"drawtext={font_opt}text='{linea2}':x={box_x + 24}:y={box_y + int(box_h * 0.58)}"
                    f":fontsize={fs_sub}:fontcolor=#E5E7EB:enable='{en}'"
                )

    if render_cfg.get("mostrar_fecha_overlay") and fecha_txt:
        fs_f = max(14, int(target_h * 0.019))
        logo_pos = str(render_cfg.get("logo_posicion") or "top-right").lower()
        x_f = "w-tw-28" if logo_pos == "top-left" else "28"
        draw_ops.append(
            f"drawtext={font_opt}text='{escapar_drawtext(fecha_txt)}':x={x_f}:y=26"
            f":fontsize={fs_f}:fontcolor=white@0.82:box=1:boxcolor=black@0.42:boxborderw=8"
        )

    if draw_ops:
        filtros.append(f"[{v_cur}]{','.join(draw_ops)},format=yuv420p[v_main_f]")
        v_cur = "v_main_f"

    # 4. Audio principal (2 pasadas -14 LUFS o silencio si el origen no tiene pista de audio)
    if info_origen.get("has_audio", True):
        cadena_a = construir_cadena_audio_voz(medicion_audio, lufs=lufs, tp=tp, lra=lra)
        filtros.append(f"[0:a]{cadena_a}[a_main]")
    else:
        filtros.append(
            f"anullsrc=r=48000:cl=stereo,atrim=0:{max(0.5, duracion_s):.3f},asetpts=PTS-STARTPTS[a_main]"
        )

    # 5. Concatenación opcional con intro y cierre normalizados (silencio automático si no traen audio)
    tramos_concat: list[tuple[str, str]] = []

    def _agregar_tramo_extra(etiqueta: str, idx: int, info_extra: dict[str, Any]) -> None:
        filtros.append(
            f"[{idx}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
            f"fps={fps_out},setsar=1,format=yuv420p,setpts=PTS-STARTPTS[v_{etiqueta}]"
        )
        if info_extra.get("has_audio"):
            filtros.append(
                f"[{idx}:a]loudnorm=I={lufs:.1f}:TP={tp:.1f}:LRA={lra:.1f},"
                f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a_{etiqueta}]"
            )
        else:
            dur_ex = max(0.5, float(info_extra.get("duration") or 1.0))
            filtros.append(
                f"anullsrc=r=48000:cl=stereo,atrim=0:{dur_ex:.3f},asetpts=PTS-STARTPTS[a_{etiqueta}]"
            )
        tramos_concat.append((f"[v_{etiqueta}]", f"[a_{etiqueta}]"))

    if idx_intro is not None and info_intro is not None:
        _agregar_tramo_extra("intro", idx_intro, info_intro)

    tramos_concat.append((f"[{v_cur}]", "[a_main]"))

    if idx_cierre is not None and info_cierre is not None:
        _agregar_tramo_extra("cierre", idx_cierre, info_cierre)

    if len(tramos_concat) == 1:
        v_map = tramos_concat[0][0]
        a_map = tramos_concat[0][1]
    else:
        entradas_c = "".join(f"{v}{a}" for v, a in tramos_concat)
        filtros.append(f"{entradas_c}concat=n={len(tramos_concat)}:v=1:a=1[v_out][a_out]")
        v_map = "[v_out]"
        a_map = "[a_out]"

    cmd.extend(["-filter_complex", ";".join(filtros)])
    cmd.extend(["-map", v_map, "-map", a_map])
    cmd.extend(video_enc_args)
    cmd.extend(["-pix_fmt", "yuv420p", "-r", str(fps_out)])
    cmd.extend(["-c:a", "aac", "-b:a", audio_bitrate, "-ar", "48000", "-ac", "2"])
    cmd.extend(["-movflags", "+faststart", str(ruta_tmp_salida)])
    return cmd, codec_usado


def renderizar_predica(
    *,
    ruta_origen: str | Path,
    ruta_salida: str | Path,
    inicio_s: float,
    fin_s: float,
    render_cfg: dict[str, Any],
    titulo_overlay: str = "",
    predicador_overlay: str = "",
    fecha_iso: str = "",
    formato_fecha: str = "YYYY-MM-DD",
    perfil_override: str | None = None,
    forzar_cpu: bool = False,
) -> ResultadoRender:
    """Recorta, normaliza audio en 2 pasadas (-14 LUFS) y comprime con escritura atómica."""
    origen = Path(ruta_origen).resolve()
    destino = Path(ruta_salida).resolve()
    if not origen.is_file():
        raise FileNotFoundError(f"Archivo fuente no encontrado: {origen}")
    if origen == destino:
        raise ValueError("La ruta de salida jamás puede coincidir con el archivo original OBS.")

    duracion_s = max(0.0, float(fin_s) - float(inicio_s))
    if duracion_s < 0.5:
        raise ValueError(f"Duración de corte inválida ({duracion_s:.2f} s).")

    info_origen = probe_media(origen)
    if not info_origen.get("has_video"):
        raise ValueError(f"El archivo fuente no contiene pista de vídeo válida: {origen}")

    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp_salida = destino.with_name(destino.stem + ".tmp.mp4")
    if tmp_salida.exists():
        tmp_salida.unlink(missing_ok=True)

    lufs = float(render_cfg.get("audio_lufs", -14.0))
    tp = float(render_cfg.get("audio_tp", -1.5))
    lra = float(render_cfg.get("audio_lra", 11.0))

    medicion: dict[str, str] | None = None
    if info_origen.get("has_audio", True):
        medicion = medir_audio_pasada1(origen, inicio_s, duracion_s, lufs=lufs, tp=tp, lra=lra)

    cmd, codec_usado = construir_comando_render(
        ruta_origen=origen,
        ruta_tmp_salida=tmp_salida,
        inicio_s=inicio_s,
        duracion_s=duracion_s,
        info_origen=info_origen,
        medicion_audio=medicion,
        render_cfg=render_cfg,
        titulo_overlay=titulo_overlay,
        predicador_overlay=predicador_overlay,
        fecha_iso=fecha_iso,
        formato_fecha=formato_fecha,
        perfil_override=perfil_override,
        forzar_cpu=forzar_cpu,
    )

    guardia = GuardiaTermica(
        temp_parar=int(render_cfg.get("temp_gpu_parar", 74)),
        temp_seguir=int(render_cfg.get("temp_gpu_seguir", 69)),
        etiqueta="compresor-predicas",
        desactivada=bool(render_cfg.get("sin_guardia_termica", False)) or ("nvenc" not in codec_usado),
    )

    try:
        guardia.revisar(forzar=True)
        with TurnoGPU("compresor-predicas", desactivado=("nvenc" not in codec_usado)):
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                check=False,
            )
            if proc.returncode != 0:
                # Si NVENC falló en tiempo de ejecución (driver/B-frames), reintentar en CPU
                if "nvenc" in codec_usado and not forzar_cpu:
                    tmp_salida.unlink(missing_ok=True)
                    cmd_cpu, codec_usado = construir_comando_render(
                        ruta_origen=origen,
                        ruta_tmp_salida=tmp_salida,
                        inicio_s=inicio_s,
                        duracion_s=duracion_s,
                        info_origen=info_origen,
                        medicion_audio=medicion,
                        render_cfg=render_cfg,
                        titulo_overlay=titulo_overlay,
                        predicador_overlay=predicador_overlay,
                        fecha_iso=fecha_iso,
                        formato_fecha=formato_fecha,
                        perfil_override=perfil_override,
                        forzar_cpu=True,
                    )
                    proc = subprocess.run(
                        cmd_cpu,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                        check=False,
                    )
                if proc.returncode != 0:
                    raise RuntimeError(f"FFmpeg falló al renderizar {origen.name}: {(proc.stderr or '').strip()[-400:]}")

        info_out = probe_media(tmp_salida)
        if not info_out.get("has_video") or float(info_out.get("duration") or 0.0) <= 0.2:
            raise RuntimeError("El archivo renderizado no pasó la validación ffprobe.")
        tam_bytes = tmp_salida.stat().st_size
        if tam_bytes <= 0:
            raise RuntimeError("El archivo renderizado está vacío.")

        os.replace(tmp_salida, destino)
    except Exception:
        tmp_salida.unlink(missing_ok=True)
        raise

    return ResultadoRender(
        ruta_salida=destino,
        tamano_bytes=tam_bytes,
        duracion_s=float(info_out["duration"]),
        codec_usado=codec_usado,
        perfil=perfil_override or str(render_cfg.get("perfil") or "ligero_hevc"),
        loudnorm_dos_pasadas=medicion is not None,
    )
