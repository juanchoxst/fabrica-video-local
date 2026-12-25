# Estándar Gráfico Pro del Estudio (Agnóstico al Tema)

> Aplica a todo vídeo del estudio. Prioriza **vídeo real en movimiento**, **audio expresivo** y **dirección de arte limpia** sobre plantillas web o fotos congeladas.

## 1. Leyes Universales Anti-Slop
1. **Movimiento real primero:** usa clips de vídeo reales (`buscar_video_real.py`), cámara A-roll, mapas `mapa_pro.mjs` o clips hero autorizados. Nunca construyas un vídeo entero encadenando fotos congeladas o diapositivas de texto.
2. **Cero "chrome" de plantilla IA:** cero contadores en esquinas (`01 / CAPÍTULO`), cero marcos HUD, cero cajas oscuras repetidas con borde fino, cero grano SVG estático (`dp-grain`), cero fades planos `opacity: 0 -> 1` entre escenas.
3. **1 solo foco por plano y 0 redundancia textual:** en `9:16` con subtítulos deja el encuadre limpio (`75–85 %`), usa `0–1` ancla ultracorta (`≤ 4` palabras) y máximo `1` bloque de datos (`≤ 18` palabras) en todo el Short. Créditos siempre abajo a la derecha (`15–18 px`, opacidad `0.55–0.65`).
4. **3 planos de profundidad y luz legible (en 3D/escenas):** `FG → MG → BG`, luces prácticas motivadas y exposición legible en móvil (`YAVG >= 65` noche / `>= 95` general). Prohibidos presets oscuros (`exposure <= -0.25`).
5. **Cortes en movimiento y montaje real:** usa **DaVinci Resolve 21** (`herramientas/exportar_davinci.py` → FCPXML 1.9) para piezas que requieran ritmo fino, J-cuts/L-cuts y etalonaje manual; usa **HyperFrames** para subtítulos V3 sin caja (`cine_editorial`), documentos, mapas y Shorts ágiles.

## 2. Motores Técnicos Aprobados
- **Mapas:** `buscar_silueta_mapa.py` + `mapa_pro.mjs` (siluetas neón + pines geo-anclados cuadro a cuadro).
- **Three.js 3D local:** skill `motion-3d` (unificado sobre `herramientas/vision_env` y FFmpeg del sistema) o `escena_25d_threejs.html` v2 (`RoomEnvironment + EffectComposer + UnrealBloomPass + OutputPass`).
- **Blender 5.3 + Sculta (solo objetos/arquitectura/escalas puntuales):** obligatorio `herramientas/blender_lookdev_pro.py` (Bevel + AO edge wear + Gobos + ciclorama curvo) y Motion Blur real (`blender_mp4_helper.py`).
- **Puentes 2.5D secundarios (`≤ 30 %` del metraje):** `escena_25d_cine.py --modo relieve` para museos CC0 o `profundidad_3d.py` (Depth Anything V2 GPU).
- **Subtítulos V3:** `generar_subtitulos_hf.py --estilo cine_editorial` (sin caja negra CapCut; alternativas `netflix_sobrio`, `viral_limpio`).

## 3. Control Visual (STOP GATE #2)
Antes de cualquier render largo, revisar 2–3 fotogramas clave con `read_file`. Rechazo automático por oscuridad móvil (`YAVG < 65` noche / `< 95` general), redundancia textual, cajas repetitivas, aristas 90° sin bevel, pines de mapa corridos o texto chocando con subtítulos.
