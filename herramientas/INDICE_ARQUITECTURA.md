# Índice Compacto de Arquitectura — Estudio Audiovisual Local

> Consulta este archivo antes de recorrer carpetas o cargar skills.

## 1. Flujo Real-Motion e Híbrido (DaVinci Resolve + HyperFrames)
| Etapa | Herramienta Determinista | Entradas / Salidas |
|---|---|---|
| **Centro de Control** | `Estudio.cmd` (`herramientas/menu_estudio.py` + `herramientas/gestor.py`) | Panel visual, vista previa, exportaciones, historial y limpieza segura |
| **Vídeo Real & Evidencia** | `herramientas/buscar_video_real.py` + `herramientas/buscar_evidencia.py` + `herramientas/verificar_recursos.py` + `herramientas/ingerir_youtube.py` | Clips reales MP4 `30 fps` (Archive.org, Wikimedia, Pexels) + Museos CC0 + `realidad_visual` + subtítulos VTT |
| **Voz Humana Real (#1) o TTS** | `herramientas/audio_humano_pro.py` (UVR + recorte silencios + master + Whisper) · Alternativa: `herramientas/qwen-tts/generar_guion.py` | `voz_cruda.wav` o `guion.json` → `locucion_completa.wav` + `*_palabras.json` + `.srt` |
| **Audio & Música Moderna** | `herramientas/mezcla_audio/mezclar.py` + `herramientas/recursos/ingestar_audio.py` | `banda.json` + `cues.json` + música moderna (`recursos/musica/`, 0 Kevin MacLeod) + SFX reales CC0 (`recursos/sfx/estudio_real/`) → `audio_master.wav` (`-14.0 LUFS`) |
| **Mapas Reales Neón** | `herramientas/buscar_silueta_mapa.py` + `herramientas/mapa_pro.mjs` (`--gpu` opcional + caché de tiles) | GeoJSON real + siluetas neón + pines geo-anclados cuadro a cuadro → `<nombre>.mp4` (seek-exacto) + `-track.json` + `-qa.jpg` |
| **Cámara Real (A-roll / Prédicas)** | `herramientas/reencuadre_inteligente.py` (YuNet CPU + FFmpeg NVENC) + `herramientas/lote_clips.py` + `herramientas/mejora-aroll/` (`limpiar_tomas_aroll.py`, `mejorar_aroll_gpu.py`, `separar_objeto_sam2.py`, `efectos_aroll_gpu.py`) | Seguidor de rostros 16:9→9:16 (0 VRAM en tracking) + fábrica en lote + limpieza de silencios con jump-cut zoom + bokeh RVM + SAM 2.1 con offload CPU |
| **Prédicas OBS → YouTube (Lote)** | `herramientas/predicas_lote.py` + `herramientas/predicas_youtube/` (`db.py`, `fechas.py`, `detector_alabanza.py`, `whisper_parcial.py`, `biblia_titulos.py`, `revision_html.py`, `compresor.py`, `subidor_youtube.py`) | Pipeline 100 % local (SQLite + `plan_predicas.csv` + `reporte_revision.html` offline): fechas OBS anti-remux, DSP v2 anti-alabanza (modulación silábica 3–6 Hz + salto anuncios), 66 libros bíblicos sin LLM, compresión NVENC 3-niveles con arreglo mono L/R + micro-fades + fichas manuales `.txt` y subida manual o API v3 |
| **3D Puntual & Puentes 2.5D** | `.agents/skills/motion-3d/motor/hacer.py` (Three.js sobre `vision_env`), `blender_lookdev_pro.py` + `blender_mp4_helper.py` + `sculta_prop.py` + `buscar_3d_libre.py`, `manim/grafica_pro.py`, `profundidad_3d.py`, `escena_25d_cine.py`, `paralaje_nativo_25d.py` | Solo para objetos técnicos, diagramas, museos CC0 o puentes puntuales (`≤ 30 %` del metraje; 0 humanos 3D/SVG) |
| **Subtítulos V3 & Overlays HF** | `herramientas/hyperframes/kit_estudio/generar_subtitulos_hf.py` (`--diccionario`, `--palabras-clave`, `--top-px`) + `herramientas/visual_engine/compilar.py` | Subtítulos V3 sin caja (`cine_editorial`) + documentos resaltados, splits y overlays puntuales |
| **Montaje Final (2 Rutas)** | **DaVinci Resolve 21:** `herramientas/exportar_davinci.py` (`montaje_davinci.fcpxml` + pista V2 + `.srt`) · **HyperFrames MP4:** `herramientas/administrar.py render` | Timeline FCPXML 1.9 con duraciones reales y marcadores exactos o MP4 GPU directo `30 fps` |
| **QA, Térmica & Seguridad** | `herramientas/_gpu_guard.py` (`TurnoGPU` + `GuardiaTermica`) + `herramientas/estudio.py` + `herramientas/qa_local.py` (`--zonas-seguras` + P10 luma) + `herramientas/auditar_repo.py` + `herramientas/candado_nucleo.py` | 1 proceso GPU + protección 74 °C→69 °C, zonas seguras UI, YAVG/P10, `-14.0 LUFS`, privacidad Git y candado Solo Lectura |

## 2. Skills Activas (11 Skills Limpias, Cero Contradicciones)
- Dirección y guion: `produccion-video-completa`, `guiones-y-retencion`
- Audio y voz: `audio-y-voz-pro`
- Visuales por especialidad: `narrativa-visual-hibrida`, `camara-aroll-y-predicas`, `predicas-lote-youtube`, `mapas-3d-etiquetados`, `hyperframes-estudio-pro`, `motion-3d`, `cine-3d-puro`, `miniaturas-youtube-ctr`

## 3. Pruebas y Mantenimiento
- Pruebas: `python -B -m unittest discover -s herramientas -p "test_*.py" -b`
- Auditoría Git: `python -B herramientas/auditar_repo.py --todo`
- Panel local: `Estudio.cmd` (`Estudio.cmd gestor`, `Estudio.cmd previsualizar`, `Estudio.cmd limpiar`)
