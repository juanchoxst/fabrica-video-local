---
name: camara-aroll-y-predicas
description: >-
  Formato #4 (Cámara Real + Gráficos y Prédicas): limpieza de silencios y tomas repetidas
  (Whisper + NVENC), bokeh óptico 35 mm con RobustVideoMatting FP16, rotoscopia SAM 2.1,
  efectos detrás del presentador y pipeline completo para convertir prédicas largas (16:9)
  en 10-20 clips verticales 9:16 listos para publicar.
---

# Cámara Real (A-Roll), Efectos GPU y Recorte de Prédicas

Todo corre en GPU (`herramientas/qwen-tts/.venv` CUDA + `h264_nvenc`). Un proceso GPU a la vez.

## 1. Limpieza de Silencios y Tomas Repetidas (`limpiar_tomas_aroll.py`)
```powershell
# 1. Simulación obligatoria (--dry-run) y revisión con el usuario
python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada proyectos/<p>/aroll_crudo.mp4 --transcribir --dry-run
# 2. Render limpio en GPU (micro-fades 15 ms sin clics; usa --solo-silencios si no hubo repeticiones)
python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada proyectos/<p>/aroll_crudo.mp4 --plan proyectos/<p>/aroll_crudo_plan_cortes.json --salida proyectos/<p>/aroll_limpio_30fps.mp4
```

## 2. Bokeh Óptico + Color 35 mm (`mejorar_aroll_gpu.py` — RVM FP16)
```powershell
# Prueba antes/después en 1 fotograma (revisar con read_file)
.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\mejorar_aroll_gpu.py --entrada proyectos/<p>/aroll_limpio_30fps.mp4 --prueba-frame 5 --salida proyectos/<p>/antes_despues.jpg
# Render completo NVENC
.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\mejorar_aroll_gpu.py --entrada proyectos/<p>/aroll_limpio_30fps.mp4 --salida proyectos/<p>/aroll_cine_gpu.mp4
```
- **Solo A-roll mirando a cámara:** nunca muestres al presentador leyendo voz en off.
- **Ritmo:** punch-in suave (`scale 1.00 -> 1.08`) o corte a B-roll real/mapa cada `4–6 s`.

## 3. Objetos y Efectos Detrás del Sujeto (`SAM 2.1` + `efectos_aroll_gpu.py`)
- **Rotoscopia de productos/manos (`SAM 2.1`):**
  ```powershell
  .\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\mejora-aroll\separar_objeto_sam2.py --entrada clip.mp4 --puntos-pos "540,960" --puntos-neg "100,100" --preview-frame 0 --salida-dir proyectos/<p>/sam2
  ```
- **Efectos GPU detrás del presentador (`efectos_aroll_gpu.py`):** `backdrop_word`, `spotlight`, `lean_in`, `pause_point` (validar primero con `--prueba-segundo <t>`).
- **Overlays editoriales puntuales (`visual_engine/aroll_efectos.py`):** usar con moderación sin tapar ojos ni invadir subtítulos (`top: 1288px` en `9:16`).

## 4. Pipeline Dedicado: Prédicas / Charlas 16:9 → 10–20 Clips Virales 9:16
- **Separación estricta de marca:** selecciona explícitamente el perfil `--marca <perfil>` configurado en `herramientas/marcas.json` (o `ninguna`) sin mezclar identidades entre canales o clientes.
- **Editorial:** claridad, autenticidad y ritmo natural; **prohibidos** clichés manipuladores tipo *"comenta amén"* o *"no pases este video"*.
- **Flujo rápido:**
  1. Descarga si viene de YouTube: `python herramientas/yt-dlp/descargar.py "<URL>" --max-altura 1080 --salida-dir proyectos/<p>`
  2. Transcripción completa CUDA: `.\herramientas\qwen-tts\.venv\Scripts\python.exe herramientas\whisper\transcribir.py <video> --modelo large-v3-turbo --idioma es`
  3. Minería: proponer tabla de 10–17 clips autocontenidos (`45–95 s`) con gancho y cierre; esperar aprobación del usuario.
  4. Reencuadre 9:16 + bokeh RVM (`mejorar_aroll_gpu.py`) + limpieza eco salón (`limpiar_voz_ia.py --modo predica`).
  5. Si lleva remate narrado, pegar con `0.16 s` de respiro, transcribir pista unida, mezclar a `-14.0 LUFS` (`mezclar.py --banda banda.json --preset short --cola 0`) y exportar con subtítulos V3 (`--estilo cine_editorial`) o llevar a DaVinci Resolve (`exportar_davinci.py`).
