---
name: cine-3d-puro
description: >-
  3D puntual y gráficas matemáticas locales: Blender 5.3 + Sculta + `blender_lookdev_pro.py` +
  `buscar_3d_libre.py` (Poly Haven/ambientCG/Sketchfab CC0) + `blender_mp4_helper.py` SOLO para
  objetos simbólicos, arquitectura o escalas donde el 3D aporte valor real, y Manim CE para
  gráficas matemáticas limpias. PROHIBIDO humanos 3D por código en narrativa.
---

# 3D Puntual (Blender 5.3 + Sculta) y Gráficas Matemáticas (Manim CE)

> **Criterio de uso:** No fuerces 3D hecho por código para escenas narrativas complejas donde un clip de vídeo real o `motion-3d` (Three.js) se ve mucho mejor y tarda 5× menos. Usa Blender únicamente para **objetos simbólicos hero, arquitectura puntual o escalas físicas**, y Manim CE para **finanzas, matemáticas y gráficas precisas**. **PROHIBIDOS humanos 3D (`MPFB2` / maniquíes).**

## 1. Blender 5.3 + Sculta + Lookdev Pro (`herramientas/blender_lookdev_pro.py`)
Todo plano Blender DEBE cumplir: (1) 3 planos de profundidad (`FG → MG → BG`), (2) iluminación legible en móvil (`YAVG >= 95` general / `>= 65` noche; **nunca `exposure <= -0.25`**), (3) Motion Blur real y (4) cero aristas 90° sin bevel ni plástico plano.

1. **Assets CC0 reales (máx. 2K):** `python herramientas/buscar_3d_libre.py --buscar "..." --fuente todas` + `herramientas/blender_assets_loader.py` (`recursos/assets_3d/catalogo_assets.json`).
2. **Props rígidos a medida (`sculta_prop.py`):** compila `.sculta` → `.glb` estanco + preview PNG + plano SVG.
3. **Lookdev PBR obligatorio (`herramientas/blender_lookdev_pro.py`):**
   - `estilizar_prop_sculta(objs, material="bronce_patinado|oro_envejecido|acero_cepillado|piedra_tallada|madera_curada|ceramica_mate|vidrio_fisico", bevel_segments=3)`
   - `configurar_estudio_pro(scene, preset="estudio_producto_lujo|museo_gobo_calido|maqueta_editorial_dia|diorama_nocturno_legible|arquitectura_dramatica")`
   - `crear_ciclorama_pro(...)` (pared curva infinita, cero horizontes cortados).
4. **Cámara y VRAM 8 GB (`herramientas/blender_camara_cine.py`):** `configurar_limite_vram_8gb(scene, max_tex=2048)` + `crear_rig_camara_cine(...)` + Rack Focus DOF.
5. **Render directo a MP4 (`herramientas/blender_mp4_helper.py`):**
   - Ágil: `configurar_eevee_mp4(..., samples=32, raytracing=True, motion_blur=True, shutter=0.5)`
   - Hero metal/vidrio/gobos: `configurar_cycles_optix_mp4(..., samples=32..64, motion_blur=True, shutter=0.5)` (`OPTIX Denoiser` + `AgX - Medium High Contrast`, `gopsize=15`, `max_b_frames=0`).
6. **Validar fotograma hero antes de renderizar** (`read_file` en STOP GATE #2).

## 2. Gráficas y Ecuaciones Matemáticas (`Manim CE`)
- Binario aislado: `herramientas/manim/.venv/Scripts/manim.exe` y generador conectado a Look Packs: `herramientas/manim/grafica_pro.py`.
```powershell
# Vertical 9:16 transparente o MP4 30fps
.\herramientas\manim\.venv\Scripts\manim.exe render -r 1080,1920 --fps 30 -t script.py NombreEscena
# Horizontal 16:9 1080p/4K
.\herramientas\manim\.venv\Scripts\manim.exe render -qh --fps 30 script.py NombreEscena
```
Para seek exacto en HyperFrames o DaVinci, exportar a MP4 `30 fps` `yuv420p` (`-g 15 -bf 0`) o fondo transparente `-t`.
