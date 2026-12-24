# Estándar Gráfico Pro del Estudio (Precedente Permanente — Agnóstico al Tema)

> **Ámbito:** Aplica a **todo vídeo del estudio sin importar el tema** (ciencia, historia, tecnología, finanzas, arquitectura, actualidad, producto, Biblia o divulgación). Ningún agente puede volver a producir gráficos con estética "CAD pelado", "Canva/PowerPoint plano", "subtítulos en caja negra", "HUDs/tarjetitas genéricas" ni "escenas negras ilegibles en móvil".

---

## 1. Leyes Universales de Dirección de Arte (Anti-Slop — `motionmaxxing` + Referencias 3D)

Antes de construir cualquier plano (en Blender, Three.js, Profundidad 3D o HyperFrames), respeta estas 6 leyes:
1. **Siempre 3 planos de profundidad (FG → MG → BG):** primer plano que encuadra (vegetación, arco, piedra, desenfoque cercano) → sujeto/acción (MG) → fondo con atmósfera y luz (BG). Nunca un objeto aislado en un vacío gris.
2. **Luz motivada visible + volumetría/bloom:** incluye fuentes prácticas dentro del mundo (faroles, ventanas con gobo, pantallas, haces de luz) y contraste cálido/frío real.
3. **Acción física continua (0 frames muertos):** cada toma debe tener vida (mecanismo en marcha, partículas, humo, agua, rack focus, cámara con curva orgánica). **Cortes siempre en movimiento**, nunca en reposo muerto.
4. **Prohibido el "chrome" de página / slop IA:** cero esquinas con contadores decorativos (`01 / CAPÍTULO`), cero marcos HUD fijos, cero tarjetas genéricas con borde fino sobre negro, cero fades `opacity: 0 -> 1` sin intención física, cero objetos clavados en las mismas coordenadas durante 3+ tomas.
5. **1 solo foco por plano y 0 redundancia textual:** en `9:16` con subtítulos no repitas lo que dice la voz en pastillas ni cajas. Deja respirar el arte el `75–85 %` del encuadre.
6. **GSAP Pro offline (`gsap-video-pro`):** aprovecha `SplitText`, `DrawSVG`, `MorphSVG`, `MotionPath`, `CustomEase` y `ScrambleText` (ya instalados en `kit_estudio/vendor/gsap_plugins/`) con curvas físicas reales (`power3.out`, `sine.inOut`, `CustomEase`), nunca `ease: "none"` en cámaras ni `filter: drop-shadow`.

---

## 2. Motor 3D Local en Blender 5.3 + Sculta (0 % IA generativa — Skill `cine-3d-puro`)

Obligatorio para escenarios, objetos hero, maquetas, dioramas, arquitectura, mecanismos y escalas:

1. **Motion Blur real obligatorio:** usar siempre `herramientas/blender_mp4_helper.py` (`configurar_cycles_optix_mp4` o `configurar_eevee_mp4`), que activa `use_motion_blur = True` y `motion_blur_shutter = 0.5` junto con `AgX - Medium High Contrast`.
2. **Prohibido meter geometría CAD/Sculta o primitivas sin Lookdev:** todo `.glb` de `sculta_prop.py` o malla procedural DEBE pasar por `herramientas/blender_lookdev_pro.py`:
   * `estilizar_prop_sculta(objs, material=..., bevel_width=..., bevel_segments=3)` → Bevel real + `Weighted Normal` + shaders PBR procedurales triplanares con **roughness breakup**, **micro-bump** y **Ambient Occlusion edge wear** (`bronce_patinado`, `oro_envejecido`, `acero_cepillado`, `piedra_tallada`, `madera_curada`, `ceramica_mate`, `vidrio_fisico`).
3. **Iluminación cinematográfica legible en móvil (`YAVG 95–145`):**
   * Prohibidos los presets oscuros (`exposure <= -0.25` o `ibl_strength <= 0.14`).
   * Usar `configurar_estudio_pro(scene, preset=...)` (`estudio_producto_lujo`, `museo_gobo_calido`, `maqueta_editorial_dia`, `diorama_nocturno_legible`, `arquitectura_dramatica`), con **Gobos arquitectónicos reales** y compositor `Glare Fog Glow`.
4. **Ciclorama infinito o entorno real:** usar `crear_ciclorama_pro(...)` (pared curva infinita sin horizonte cortado) o arquitectura PBR real.
5. **Cámara cinematográfica:** usar `blender_camara_cine.py` (curvas Bézier, órbita, Rack Focus DOF y handheld sutil). **Prohibidos humanos 3D por código (`MPFB2` / maniquíes) en narrativa.**

---

## 3. Motor 3D Local en Three.js WebGL (0 % IA generativa — Skill `motion-3d` + `escena_25d_threejs.html`)

1. **Motor principal de Motion Graphics 3D en Three.js:** usar la skill **`motion-3d`** (`.agents/skills/motion-3d/motor/hacer.py`) con sus 10 recetas de plató (despiece explotado, maqueta nocturna, estudio en corte, datos en rascacielos, producto con reflejos, biseles, bokeh, bloom, sombras de contacto y autorrevisión 0–12).
2. **Para escenas WebGL embebidas en HyperFrames:** partir siempre de [`herramientas/hyperframes/kit_estudio/componentes/escena_25d_threejs.html`](../herramientas/hyperframes/kit_estudio/componentes/escena_25d_threejs.html) v2:
   * `PMREMGenerator` + `RoomEnvironment` (IBL obligatorio — jamás metal sin entorno).
   * `EffectComposer` + `RenderPass` + `UnrealBloomPass` + `OutputPass` (`ACESFilmicToneMapping`).
   * `RoundedBoxGeometry` / biseles + `MeshPhysicalMaterial` (`clearcoat`, `transmission`, mapa procedural de `roughnessMap`/`bumpMap`) + `PCFSoftShadowMap` + partículas 3D + easing real GSAP.

---

## 4. Motor 2.5D por Profundidad Real GPU (cuando se parte de arte o fotografía)

1. **Estándar prioritario:** `herramientas/profundidad_3d.py` (**Depth Anything V2 GPU + Iterative Depth Warp anti-ghosting + Rack Focus DOF real + atmósfera viva 30 fps**: humo volumétrico detrás del primer plano, polvo/brasas 3D, parpadeo de luz cálida y óptica 35 mm en GPU).
2. **Jubilado como estándar hero:** `recortar_25d.py` (`GrabCut + INPAINT_TELEA`) queda solo como utilidad puntual para siluetas simples sobre archivo, nunca como motor principal.

---

## 5. Subtítulos V3 y Gráficos Editoriales (Cero "Canva / CapCut barato")

1. **Subtítulos:** `generar_subtitulos_hf.py` V3 usa `--estilo cine_editorial` por defecto (**sin caja oscura rectangular**, scrim degradado óptico en la base, sombra multicapa y entrada física GSAP). Alternativas oficiales: `netflix_sobrio` y `viral_limpio`.
2. **Gráficos y créditos:** prohibidos los fades planos `opacity: 0 -> 1` sin física, prohibido el grano falso de cuadrícula, y créditos siempre abajo a la derecha muy discretos (`15–18 px`, sin cajas centrales).

---

## 6. Control Visual Obligatorio (Cero Videos Basura)

Antes de cualquier render largo (sin importar el motor):
1. Generar **fotograma hero + tira QA 3-frames (inicio · medio · fin)** y auditar con `read_file`.
2. Rechazo automático inmediato si aparece: *ghosting* en bordes finos, aristas 90° sin bevel, horizonte cortado, superficies plásticas sin micro-rugosidad, escenas subexpuestas (`YAVG < 65` noche / `< 95` general), movimiento lineal robótico, HUDs decorativos o cajas opacas tapando el arte.
