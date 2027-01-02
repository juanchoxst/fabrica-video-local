---
name: narrativa-visual-hibrida
description: >-
  Formato #2 (Narrativa Visual Cinematográfica en Movimiento Real) y apoyo visual de Formato #1:
  combina clips de vídeo reales (propios, archivo CC0, stock `buscar_video_real.py` o vídeo
  generativo autorizado en planos hero) con puentes puntuales de museo CC0 o profundidad 3D
  (máx. 30 % del metraje). Elimina el aspecto de slideshow de fotos congeladas de IA.
---

# Narrativa Visual Híbrida (Movimiento Real Primero)

> **Regla de oro:** Un relato cinematográfico necesita **movimiento real en los momentos humanos clave**. Prohibido entregar un vídeo entero hecho de 8 imágenes fijas de IA con zoom lento.

## 1. Jerarquía de Material Visual (en orden de calidad real)
1. **Clips de vídeo reales (`buscar_video_real.py` + BajaYa local / 8 directorios):** B-roll real de personas, familias, paisajes, manos, fuego, agua, calles y archivo en **Mixkit**, **YouTube CC** (descargado vía **BajaYa local `http://192.168.1.5:8899`** con respaldo `yt-dlp`), **Wikimedia Commons**, **NASA**, **Internet Archive** y (con API key opcional) **Pexels / Pixabay / Coverr**. Guarda siempre `.mp4.json` con `credito_corto` para citar al autor discretamente abajo a la derecha (`15–18 px`, opacidad `0.55–0.65`).
   ```powershell
   python herramientas/buscar_video_real.py --listar-directorios
   python herramientas/buscar_video_real.py --buscar "family dinner candles" --fuente todas --limite 4
   python herramientas/buscar_video_real.py --descargar "<URL_YOUTUBE_O_MP4>" --salida "proyectos/<p>/clips/escena.mp4" --duracion 8
   ```
2. **Planos hero en movimiento (para personajes históricos/bíblicos donde no existe archivo real):**
   - Usa clips propios o autorizados (ej. vídeo generativo expresamente aprobado por el usuario en los **3–5 planos clave** de `3–5 s`, nunca todo el vídeo).
   - Igualación visual entre clips con `herramientas/acabado_cine.py` (`--grano`, `--halation`) o etalonaje unificado en **DaVinci Resolve**.
3. **Puentes secundarios de museo CC0 o 2.5D (MÁXIMO 25–30 % del vídeo):**
   - **Obras maestras de museos CC0 (`buscar_evidencia.py --fuente museos`):** anímalas con foco de galería y micro-relieve en `escena_25d_cine.py --modo relieve`.
   - **Imagen hero puntual por profundidad GPU:** `herramientas/profundidad_3d.py` (Depth Anything V2 GPU + Rack Focus + atmósfera) o `paralaje_nativo_25d.py` solo para **1–2 tomas puente cortas (`2.5–3.5 s`)**, nunca para sostener 60 s seguidos con personajes congelados.
4. **Objetos diegéticos puntuales (`narrativa_2d.py`):**
   - Úsalos **solo para datos concretos** (tickets, facturas, relojes, pantallas; máx. `1` en un Short `9:16` con `≤ 18` palabras).
   - **PROHIBIDO** dibujar personas o escenas dramáticas en `<svg>` por código.

## 2. Continuidad y Economía Visual
- **Un solo lenguaje de color y luz** en toda la pieza (define paleta y Look Pack desde Fase 0; iguala exposición/contraste antes de exportar).
- **Cero redundancia con subtítulos (`9:16`):** deja el vídeo limpio (`75–85 %` del encuadre), `0–1` ancla ultracorta (`≤ 4` palabras) y créditos discretos abajo a la derecha (`15–18 px`, opacidad `0.55–0.65`).
- **Montaje final:** si la pieza lleva varios clips de vídeo con cortes rítmicos y diseño sonoro delicado, exporta el timeline FCPXML con `python herramientas/exportar_davinci.py --proyecto proyectos/<p>` y remátalo en **DaVinci Resolve 21**.
