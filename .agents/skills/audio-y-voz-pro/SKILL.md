---
name: audio-y-voz-pro
description: >-
  Pipeline completo de audio profesional (-14.0 LUFS): Prioridad #1 voz humana real limpia
  (`audio_humano_pro.py` + UVR GPU), Opción B Qwen3-TTS con 4 perfiles vocales realmente distintos,
  transcripción Whisper CUDA palabra por palabra, música moderna (0 Kevin MacLeod) y mezcla con
  SFX reales CC0 (`mezclar.py`).
---

# Audio, Voz, Subtítulos y Música Pro (`-14.0 LUFS`)

> **El 50 % de que un vídeo se sienta profesional o barato es el audio.** Jamás entregues voz monótona plana, cortes digitales a cero ni música MIDI de 2013.

## 1. Voz — Prioridad #1: Voz Humana Real del Presentador (Recomendado)
Grabar 1 Short real tarda 2–3 minutos y supera a cualquier TTS en naturalidad, micro-pausas y emoción.
Pipeline en 1 solo comando (`herramientas/audio_humano_pro.py`):
```powershell
# Limpia eco/ruido (UVR GPU opcional), recorta silencios largos, masteriza voz (-16 LUFS) y genera palabras.json + .srt
python herramientas/audio_humano_pro.py `
  --entrada "proyectos/<p>/voz_cruda.wav" `
  --proyecto "proyectos/<p>" `
  --limpiar dereverb      # opcional: ninguna | dereverb | denoise | predica | vocals
```
Para limpieza vocal aislada con UVR GPU (`herramientas/qwen-tts/.venv`):
```powershell
.\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\limpieza_voz\limpiar_voz_ia.py `
  --entrada "proyectos/<p>/voz_cruda.wav" --modo predica --salida "proyectos/<p>/voz_limpia.wav"
```

## 2. Voz — Opción B: Voz Clonada Local (`Qwen3-TTS`)
Solo cuando no sea posible grabar voz humana real:
- **Requisito de expresividad:** verifica `recursos/voces_referencia/banco_voces.json`. Si `documental`, `cercano` y `narrador` siguen apuntando al mismo archivo base (`voz_narrador.wav`), avisa al usuario para grabar muestras distintas por emoción.
- **Generación incremental con caché por bloque y piso de sala natural (sin cortes digitales muertos):**
  ```powershell
  .\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\qwen-tts\generar_guion.py `
    --banco recursos/voces_referencia/banco_voces.json `
    --guion "proyectos/<p>/guion.json" `
    --salida "proyectos/<p>/locucion_completa.wav"
  ```
- Usa `--dry-run` primero. Nunca compartas tu `banco_voces.json` personal en proyectos de clientes ni en Git.

## 3. Transcripción Word-Level (`Faster-Whisper` en CUDA unificado)
```powershell
.\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\whisper\transcribir.py `
  "proyectos/<p>/locucion_completa.wav" --modelo large-v3-turbo --idioma es --salida-dir "proyectos/<p>"
```
Revisa `locucion_completa.txt` y `locucion_completa_palabras.json` (corrige nombres propios/cifras antes de generar subtítulos).

## 4. Música Moderna y Diseño Sonoro (`mezclar.py`)
- **PROHIBIDO usar música de Kevin MacLeod / Incompetech** ni pistas MIDI viejas. Consulta `recursos/musica/catalogo_musica.json` e ingesta pistas modernas limpias (Pixabay curado, Uppbeat, Artlist, Epidemic o CC0 cinematográfico) colocándolas en `recursos/entrada_audio/musica/<mood>/` y corriendo:
  ```powershell
  .\herramientas\mezcla_audio\.venv\Scripts\python.exe herramientas\recursos\ingestar_audio.py --fuente "Origen" --licencia "Licencia"
  ```
- **Solo SFX reales CC0:** usa exclusivamente `recursos/sfx/estudio_real/` (`recursos/sfx/catalogo_sfx.json`). Cero pitidos sintéticos ni chimes de YouTube viejo.
- **Banda multi-acto + silencios dramáticos (`banda.json` + `cues.json`):**
  - Cambia de pista o intensidad entre actos (`banda.json`).
  - Usa `corte_musica` (`0.4–1.4 s` de caída antes de una revelación) y `subida_musica` en clímax.
  ```powershell
  .\herramientas\mezcla_audio\.venv\Scripts\python.exe .\herramientas\mezcla_audio\mezclar.py mezcla `
    --voz "proyectos/<p>/locucion_completa.wav" `
    --banda "proyectos/<p>/banda.json" `
    --sfx "proyectos/<p>/cues.json" `
    --preset cinematografico --cola 1.0 `
    --salida "proyectos/<p>/audio_master.wav"

  .\herramientas\mezcla_audio\.venv\Scripts\python.exe .\herramientas\mezcla_audio\mezclar.py analizar "proyectos/<p>/audio_master.wav"
  ```
- **Validación obligatoria:** confirmar **`Estado: OK`** (`-14.0 ± 1.0 LUFS`, pico `≤ -1.0 dBFS`).

## 5. Utilidades Auxiliares (Descarga y Upscale)
- **Descargar referencia o clip permitido (`yt-dlp`):** `python herramientas/yt-dlp/descargar.py "<URL>" --max-altura 1080 --salida-dir proyectos/<p>`
- **Escalar foto histórica o clip 2×/4× (`Real-ESRGAN` Vulkan):** `python herramientas/upscaler/escalar_gpu.py --entrada foto.jpg --salida foto_4k.png --escala 4`
