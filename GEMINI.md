# Producción local
Respeta AGENTS.md cuando exista. Verifica datos y realidad visual (`hechos.json -> realidad_visual`) y espera aprobación del guion antes de producir medios. Usa una carpeta por vídeo en `proyectos/` y un solo montaje activo.

Usa únicamente los **5 Estilos Reales** vigentes en `recursos/catalogo_estilos/catalogo_maestro.json` (sin hojas gráficas estáticas) y guarda la elección en `estilo` (`1..5`) y `look_pack` (`codice_sacro`, `prensa_archivo`, `radar_tecnico`, `editorial_claro`, `impacto_viral`):
1. **Cine Ilustrado 2.5D (`estilo: 1`, recomendado #1 para narrativa con personajes):** fotogramas hero coherentes + paralaje real (`paralaje_nativo_25d.py` / `escena_25d_cine.py`) + acabado 35 mm (`acabado_cine.py`) + objetos simbólicos 3D o diegéticos puntuales (`narrativa_2d.py` solo para datos).
2. **Cine Híbrido con Vídeo (`estilo: 2`):** clips de vídeo propios, de archivo o autorizados + planos puente 2.5D + objetos simbólicos 3D en Blender + acabado, voz, música, SFX y subtítulos en HyperFrames.
3. **Documental de Archivo y Museo (`estilo: 3`, 0 créditos IA):** `buscar_evidencia.py` (Cleveland, Art Institute of Chicago, Wikimedia, NASA, Archive) + `escena_25d_cine.py --modo relieve` / `foto_25d` + documentos resaltados, expedientes, notas y mapas.
4. **Explicador Técnico (`estilo: 4`):** `buscar_silueta_mapa.py` + `mapa_pro.mjs` (siluetas neón y pines geo-anclados cuadro a cuadro) + Blender/`Three.js` **solo para objetos, escalas o arquitectura** (sin humanos actuando) + `Manim CE` / `visual_engine`.
5. **Cámara Real + Gráficos (`estilo: 5`):** A-roll con bokeh óptico (`RVM FP16` / `SAM 2.1`), recortes de charlas/prédicas y gráficos laterales sin tapar el rostro.

**Estándar Gráfico Pro permanente (`documentacion/ESTANDAR_GRAFICO_PRO.md`, agnóstico al tema):**
- Dirección de arte anti-slop: siempre 3 planos (`FG → MG → BG`), luces prácticas + volumetría/bloom, acción física continua (0 planos muertos), cero HUDs/tarjetitas genéricas/fades planos (`motionmaxxing` + `gsap-video-pro`).
- En 3D local (Blender/Sculta — `cine-3d-puro`): usa siempre `herramientas/blender_lookdev_pro.py` (`estilizar_prop_sculta` + `configurar_estudio_pro` con Gobos y exposición legible + `crear_ciclorama_pro` curvo infinito) y Motion Blur real (`blender_mp4_helper.py`). Nunca renderices geometría CAD sin bevel ni shaders PBR con desgaste/rugosidad.
- En Three.js local (`motion-3d` / `escena_25d_threejs.html` v2): `RoomEnvironment` + `EffectComposer` + `UnrealBloomPass` + `OutputPass` + `MeshPhysicalMaterial` + micro-rugosidad + biseles.
- En 2.5D desde imagen: usa `herramientas/profundidad_3d.py` (Depth Anything V2 GPU + Rack Focus + atmósfera viva) en vez de recortes binarios `GrabCut + Telea`.
- En subtítulos: usa `generar_subtitulos_hf.py` V3 (`--estilo cine_editorial` sin caja negra por defecto).

**Prohibido:** dibujar personajes humanos en `<svg>` por código y usar humanos 3D por código en Blender para narrativa dramática. En audio usa siempre `mezclar.py --banda banda.json` + `corte_musica` / `subida_musica` (`preset short` o `cinematografico`) desde `recursos/musica/`.

Antes de editar ejecuta `python herramientas/pipeline_incremental.py --proyecto proyectos/NOMBRE --dry-run`. Valida plan, cobertura de estilo, realidad visual y recursos con `python herramientas/estudio.py --proyecto proyectos/NOMBRE`. Aplica **cero redundancia textual**: en `9:16` con subtítulos usa `0–1` ancla ultracorta (`≤ 4` palabras, sin repetir la frase hablada) y máximo `1` objeto de datos (`≤ 18` palabras) por Short; reserva las `2` pastillas + objetos diegéticos por acto para `16:9` sin subtítulos. Tras el control técnico muestra 2–3 fotogramas clave reales del propio vídeo (STOP GATE #3) y espera aprobación antes del render largo salvo dispensa expresa. Exporta con `python herramientas/administrar.py render --proyecto NOMBRE --hf hf_video --formato short|youtube`. Los scripts registran sus operaciones automáticamente; no leas ni redactes registros salvo petición explícita.

Para administrar proyectos, estilos vivos, vista previa y limpieza segura usa `Estudio.cmd` (o `Estudio.cmd gestor` / `Estudio.cmd previsualizar --proyecto "NOMBRE"`). Evita servidores persistentes en segundo plano.
