---
name: miniaturas-youtube-ctr
description: >-
  Diseño y producción de miniaturas 16:9 de alto CTR para YouTube (1920x1080 / 1280x720)
  en el estudio local: psicología de clic, regla de máximo 3 elementos,
  recorte limpio del presentador con RobustVideoMatting GPU, contraste probado en tamaño móvil
  y exportación en HyperFrames Snapshot (`1920×1080` PNG) o Blender.
---

# Miniaturas de Alto CTR para YouTube

## Principios de Alto CTR (obligatorios)
1. **Regla de los 3 elementos:** Nunca satures la portada. Máximo **3 focos visuales**:
   - **Elemento 1 (Emoción humana):** Rostro del presentador con expresión auténtica (asombro, duda, convicción o seriedad) recortado limpio en GPU (`RobustVideoMatting` / `mejorar_aroll_gpu.py`) con *rim light* cálido `#E8CF92` o frío que lo separe del fondo.
   - **Elemento 2 (Objeto / Escenario protagonista):** 1 mapa 3D, 1 objeto CGI luminoso de Blender/`motion-3d`, o 1 foto documental 35 mm con alto contraste y fondo desenfocado.
   - **Elemento 3 (Texto gancho — máximo 2 a 4 palabras):** Tipografía monumental (`Oswald` o `Montserrat Black`) que **complemente el título** del video sin repetirlo literalmente.
2. **Test de tamaño móvil (obligatorio):** El 70 % de los clics ocurren en pantalla pequeña (`~160×90 px`). Antes de entregar la miniatura final, evalúa si se entiende en menos de **1 segundo** reducida al 15 % de su tamaño.
3. **Zonas muertas de YouTube:** Deja siempre libre la **esquina inferior derecha** (ahí YouTube coloca la etiqueta negra de duración del video, ej. `12:45`).
4. **Paleta y coherencia de marca:**
   - Contraste real cálido vs. frío (azul-pizarra profundo + oro champán `#B59D6A` / marfil `#F8F4EC`, o rojo/ámbar editorial solo en puntos de tensión).
   - Evitar saturación neón chillona o aspecto plástico IA (regla de `AGENTS.md`).
5. **Variaciones A/B (siempre proponer 2 ángulos):**
   - **Opción A (Curiosidad / Misterio):** Texto provocador corto + elemento visual intrigante.
   - **Opción B (Contraste / Dato demoledor):** Número grande o comparativa visual (`antes/después`, `A vs. B`).

## Flujo técnico de producción
1. **Recorte pro del presentador (si sale en la portada):**
   - Tomar el mejor frame expresivo de cámara (o foto dedicada) y mejorar piel/ojos con `herramientas/mejora-aroll/mejorar_aroll_gpu.py` (o escalar 2×/4× con `herramientas/upscaler/escalar_gpu.py` si viene de un frame 1080p recortado).
2. **Fondo 3D o editorial:**
   - Renderizar un still 16:9 (`1920×1080`) limpio en **Blender 5.3 Cycles OptiX** o en **`motion-3d`** (`--fotograma`), siempre bien iluminado y legible (nunca negro empastado).
3. **Composición tipográfica y exportación (`HyperFrames Snapshot`):**
   - Montar la portada en `proyectos/<proyecto>/hf_miniatura/index.html` (`1920×1080`, `data-no-timeline`).
   - Exportar el PNG maestro con `.\herramientas\hyperframes\node_modules\.bin\hyperframes.cmd snapshot proyectos\<proyecto>\hf_miniatura --at 0 --json` e inspeccionarlo con `read_file`.
   - Generar versión optimizada `< 2 MB` (límite de YouTube) en JPG calidad 92 o PNG si pesa menos de 2 MB.
4. **Revisión visual obligatoria:** Abrir la imagen exportada con `read_file` y verificar legibilidad, recorte limpio del cabello/gafas, cero textos en la esquina inferior derecha y contraste real antes de entregarla al usuario.
