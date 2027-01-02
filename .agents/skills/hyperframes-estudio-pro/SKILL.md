---
name: hyperframes-estudio-pro
description: >-
  Motor de composición programática offline HyperFrames Pro + GSAP 3.15 Pro (SplitText, DrawSVG,
  MorphSVG, MotionPath, CustomEase, ScrambleText) para subtítulos V3 sin caja, documentos resaltados,
  gráficos puntuales bespoke, mapas/clips integrados y render directo MP4 GPU o exportación a DaVinci Resolve.
---

# HyperFrames Estudio Pro + GSAP 3.15 (100 % Offline)

> **Rol en el estudio:** Usa HyperFrames para lo que hace mejor (**subtítulos V3 sin caja, documentos primarios resaltados, gráficas bespoke, overlays de A-roll y Shorts rápidos**). No lo uses para encadenar diapositivas planas sobre azul oscuro; para montajes cinematográficos complejos exporta con `exportar_davinci.py` a DaVinci Resolve 21.

## 1. Creación y Subtítulos V3 (1 segundo)
```powershell
# 1. Crear base offline (fuentes OFL, GSAP + plugins locales, Three.js y marca)
python herramientas/hyperframes/kit_estudio/nuevo_proyecto_hf.py --dir proyectos/<p>/hf_video --formato 9x16 --marca ninguna --look-pack prensa_archivo --duracion 45.0

# 2. Subtítulos palabra por palabra V3 sin caja negra CapCut (top: 1288px en 9:16)
python herramientas/hyperframes/kit_estudio/generar_subtitulos_hf.py --palabras proyectos/<p>/locucion_completa_palabras.json --salida proyectos/<p>/hf_video/compositions/subtitulos.html --formato 9x16 --estilo cine_editorial
```
Estilos de subtítulo: `cine_editorial` (predeterminado), `netflix_sobrio`, `viral_limpio`, `tech_editorial` (arriba, Sans + Serif Italic con pastilla de color acento y cambio automático `--temas-tiempo 0:oscuro,5.6:claro`).
Para banners-capítulo inferiores (Estilo 11 Explicador Dual):
```powershell
python herramientas/hyperframes/kit_estudio/generar_banners_hf.py --banners proyectos/<p>/banners.json --salida proyectos/<p>/hf_video/compositions/banners.html --formato 9x16
```

## 2. Contrato Técnico Seek-Safe + GSAP Pro (OBLIGATORIO)
1. **Siempre `gsap.timeline({ paused: true })`** registrado en `window.__timelines["<composition-id>"] = tl; tl.seek(0);`.
2. **Ocultar estado inicial con `gsap.set(...)` fuera del timeline**, nunca con `tl.set(..., 0)`.
3. **NUNCA uses `ScrollTrigger`, `requestAnimationFrame` libre ni `filter: drop-shadow(...)`** (mata rendimiento GPU).
4. **Plugins GSAP 3.15 locales (`assets/vendor/gsap_plugins/`):** `SplitText`, `DrawSVGPlugin`, `MorphSVGPlugin`, `MotionPathPlugin`, `CustomEase`, `ScrambleTextPlugin`, `TextPlugin`, `Physics2DPlugin`. Registra con guarda (`if (window.DrawSVGPlugin) gsap.registerPlugin(DrawSVGPlugin);`).
5. **Solo propiedades GPU (`x`, `y`, `scale`, `rotation`, `opacity`, `clipPath`, `drawSVG`)** y curvas físicas (`power3.out`, `sine.inOut`, `CustomEase`), nunca `ease: "none"` en cámaras.
6. **Zona Segura `9:16` (`1080×1920`):** útil `left: 64..944px`, `top: 200..1240px` (subtítulos en `top: 1288px`). Créditos siempre abajo a la derecha (`bottom: 18–24px`, `right: 20–24px`, `15–18 px`, opacidad `0.55–0.65`).
7. **Clips `<video>` seek-exactos:** exportados a `30 fps`, `yuv420p`, `gopsize=15`, `max_b_frames=0`.

## 3. CLI, QA y Render (Windows + RTX 5070)
Usa **siempre `hyperframes.cmd`** en PowerShell (`lint` corre en sandbox; `snapshot` y `render` lanzan Chrome GPU y pueden requerir `BypassSandbox: true`).
```powershell
# Compilar plan_escenas.json (solo cuando uses componentes de visual_engine)
python herramientas/visual_engine/compilar.py --plan proyectos/<p>/plan_escenas.json --salida proyectos/<p>/hf_video

# QA determinista (0 tokens): recursos ausentes + sin drop-shadow + lint 0 errores
python herramientas/qa_local.py --hf proyectos/<p>/hf_video

# Snapshots clave (STOP GATE #2 — inspeccionar contact-sheet.jpg con read_file)
.\herramientas\hyperframes\node_modules\.bin\hyperframes.cmd snapshot proyectos/<p>/hf_video --at 1.0,5.0,15.0,30.0 --output proyectos/<p>/snapshots

# Render y exportación validada (-14 LUFS, 30 fps; sin re-render por peso)
python herramientas/administrar.py render --proyecto <p> --hf hf_video --formato short
```
Para montaje final en DaVinci Resolve 21: `python herramientas/exportar_davinci.py --proyecto proyectos/<p>`.
