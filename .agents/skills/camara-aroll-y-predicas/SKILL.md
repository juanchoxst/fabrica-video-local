---
name: camara-aroll-y-predicas
description: >-
  Formato #4 (Cámara Real + Gráficos y Prédicas): limpieza de silencios y tomas repetidas
  (Whisper + NVENC), bokeh óptico 35 mm con RobustVideoMatting FP16, rotoscopia SAM 2.1,
  efectos detrás del presentador y pipeline completo para convertir prédicas largas (16:9)
  en 10-20 clips verticales 9:16 listos para publicar.
---

# Cámara Real (A-Roll), Seguidor de Rostros, Efectos GPU y Recorte de Prédicas

Todo respeta 1 proceso GPU a la vez + guardia térmica (`herramientas/_gpu_guard.py`, `74 °C → 69 °C`).

## 1. Seguidor de Rostros y Reencuadre Inteligente 16:9 → 9:16 (`reencuadre_inteligente.py`)
Convierte cualquier plano horizontal con movimiento intenso (tarima, charla, entrevista o podcast) a `1080×1920 @ 30 fps` seek-exacto (`-g 15 -bf 0`) sin saturar GPU ni RAM: Pasada 1 corre YuNet ONNX en CPU streaming (`0 VRAM`, `< 150 MB RAM`) con detección de cortes, deadzone anti-temblor, look-ahead y tercio superior; Pasada 2 recorta directo en FFmpeg (`sendcmd` + `h264_nvenc`).
```powershell
# Reencuadre individual (auto | principal | podcast_corte | split_50_50) + hoja QA automática
python herramientas/reencuadre_inteligente.py --entrada proyectos/<p>/charla.mp4 --inicio 120 --fin 185 --modo auto --salida proyectos/<p>/clip01_9x16.mp4

# Solo análisis (track JSON + hoja *_qa_encuadre.jpg para revisar con read_file antes de codificar)
python herramientas/reencuadre_inteligente.py --entrada proyectos/<p>/charla.mp4 --solo-analisis --salida proyectos/<p>/clip01_9x16.mp4
```

## 2. Limpieza de Silencios y Tomas Repetidas (`limpiar_tomas_aroll.py`)
```powershell
# 1. Simulación obligatoria (--dry-run) y revisión con el usuario (protege énfasis retórico corto)
python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada proyectos/<p>/aroll_crudo.mp4 --transcribir --dry-run
# 2. Render limpio NVENC seek-exacto (chunking automático en vídeos largos + --jump-cut-zoom 1.07 opcional)
python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada proyectos/<p>/aroll_crudo.mp4 --plan proyectos/<p>/aroll_crudo_plan_cortes.json --jump-cut-zoom 1.07 --salida proyectos/<p>/aroll_limpio_30fps.mp4
```

## 3. Bokeh Óptico + Color 35 mm (`mejorar_aroll_gpu.py` — RVM FP16)
Preserva automáticamente la resolución real de entrada (9:16 o 16:9), reinicia RVM en cortes de escena y exporta seek-exacto (`-g 15 -bf 0`). En escenarios con movimiento fuerte o fondos complejos donde el bokeh pueda generar halo, prioriza `reencuadre_inteligente.py --realce-suave` (100 % nítido).
```powershell
# Prueba antes/después en 1 fotograma (revisar con read_file)
.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\mejorar_aroll_gpu.py --entrada proyectos/<p>/aroll_limpio_30fps.mp4 --prueba-frame 5 --salida proyectos/<p>/antes_despues.jpg
# Render completo NVENC
.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\mejorar_aroll_gpu.py --entrada proyectos/<p>/aroll_limpio_30fps.mp4 --salida proyectos/<p>/aroll_cine_gpu.mp4
```
- **Solo A-roll mirando a cámara:** nunca muestres al presentador leyendo voz en off.
- **Ritmo:** punch-in suave (`--jump-cut-zoom 1.07` o `lean_in`) o corte a B-roll real/mapa cada `4–6 s`.

## 4. Objetos y Efectos Detrás del Sujeto (`SAM 2.1` + `efectos_aroll_gpu.py`)
- **Rotoscopia de productos/manos (`SAM 2.1` con offload CPU por defecto para 8 GB VRAM):**
  ```powershell
  .\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\separar_objeto_sam2.py --entrada clip.mp4 --puntos-pos "540,960" --puntos-neg "100,100" --preview-frame 0 --salida-dir proyectos/<p>/sam2
  ```
- **Efectos GPU detrás del presentador (`efectos_aroll_gpu.py`):** `backdrop_word`, `spotlight`, `lean_in` (acepta `cx_rel`/`cy_rel`), `pause_point` (validar primero con `--prueba-segundo <t>`).
- **Overlays editoriales puntuales (`visual_engine/aroll_efectos.py`):** usar con moderación sin tapar ojos ni invadir subtítulos (`top: 1288px` en `9:16`).

## 5. Pipeline en Lote: Prédicas / Charlas / Podcasts 16:9 → 10–20 Clips Virales 9:16 (`lote_clips.py`)
- **Separación estricta de marca:** selecciona explícitamente `--marca <perfil>` de `herramientas/marcas.json` (o `ninguna`) sin mezclar identidades.
- **Editorial:** claridad, autenticidad y ritmo natural; **prohibidos** clichés manipuladores tipo *"comenta amén"* o *"no pases este video"*.
- **Flujo en 4 comandos (0 scripts improvisados):**
  1. Descarga si viene de YouTube: `python herramientas/yt-dlp/descargar.py "<URL>" --max-altura 1080 --salida-dir proyectos/<p>`
  2. Transcripción completa CUDA (1 sola vez): `.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\whisper\transcribir.py <video> --modelo large-v3-turbo --idioma es`
  3. Minería: proponer tabla de 10–17 clips autocontenidos (`45–95 s`) y guardar los aprobados en `proyectos/<p>/clips.json`.
  4. **Ejecución en lote** (reencuadre con seguidor de rostros + rebanado automático del `*_palabras.json` + UVR opcional + `-14 LUFS` + montaje HF o DaVinci):
     ```powershell
     # Simulación previa obligatoria
     python herramientas/lote_clips.py --video proyectos/<p>/video.mp4 --clips proyectos/<p>/clips.json --palabras proyectos/<p>/video_palabras.json --salida-dir proyectos/<p>/lote --dry-run
     # Procesar lote completo con guardia térmica
     python herramientas/lote_clips.py --video proyectos/<p>/video.mp4 --clips proyectos/<p>/clips.json --palabras proyectos/<p>/video_palabras.json --salida-dir proyectos/<p>/lote --limpiar predica --marca ninguna --realce-suave
     ```
