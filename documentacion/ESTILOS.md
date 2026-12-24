# Elección y comprobación de estilo (5 Estilos Reales + 5 Look Packs)

> **Sin hojas gráficas estáticas:** el estudio no mantiene láminas PNG de estilos porque caducan cada vez que mejora el motor. La única fuente de verdad es `recursos/catalogo_estilos/catalogo_maestro.json` (leída en vivo por `herramientas/estilo.py`, `herramientas/gestor.py` y el mezclador).

## Flujo de elección de estilo (en 2 pasos)
1. **Selección viva al iniciar el vídeo:** según el tema del guion, se recomienda **1 estilo (1–5) + 1 Look Pack + 1 alternativa**, explicando en una línea el motor real y el material que hace falta (fotogramas hero, clips propios/autorizados, archivo/museo CC0, mapas/objetos 3D o cámara real).
2. **Validación visual real sobre el propio vídeo (STOP GATE #3):** en lugar de juzgar una lámina genérica vieja, apruebas **2–3 fotogramas hero a calidad final del propio proyecto** antes de lanzar el render largo. Si quieres ver referencia previa, se abre una captura real de un proyecto reciente o el panel vivo `Estudio.cmd gestor`.

El estudio separa dos decisiones independientes para evitar que todos los vídeos se vean iguales:
1. **Estilo Real (`estilo: 1..5`)** → define el **motor y lenguaje visual principal**.
2. **Look Pack (`look_pack`)** → define la **dirección de arte** (tipografías OFL, paleta, contraste, grano y transición GSAP por defecto).

## Los 5 Estilos Reales

1. **Cine Ilustrado 2.5D** *(Recomendado #1 para narrativa con personajes)* · Fotogramas hero ilustrados con dirección de arte coherente animados en espacio 2.5D real (`paralaje_nativo_25d.py` / `escena_25d_cine.py`) + acabado 35 mm (`acabado_cine.py`) + objetos simbólicos 3D puntuales (Blender) y objetos diegéticos de datos (`narrativa_2d.py`: tickets, facturas, relojes, pantallas).
2. **Cine Híbrido con Vídeo** *(Piezas estrella con movimiento real)* · Integra clips de vídeo propios, de archivo o generados externamente bajo autorización junto con planos puente 2.5D, objetos simbólicos 3D en Blender (sin humanos 3D actuando) y acabado unificado, voz, música multi-acto, SFX y subtítulos en HyperFrames.
3. **Documental de Archivo y Museo** *(0 créditos IA · investigación, prensa y arte clásico)* · Obras maestras y grabados CC0 de museos (`buscar_evidencia.py --fuente museos`: Cleveland, Art Institute of Chicago, Wikimedia) animados con foco/relieve 2.5D (`escena_25d_cine.py --modo relieve`), fotos reales verificadas (`foto_25d`), documentos primarios resaltados (`documento_resaltado`), expedientes (`ficha_expediente`), notas manuscritas (`nota_manuscrita`), comparaciones (`evidencia_split`), cronologías y mapas satelitales reales.
4. **Explicador Técnico (Mapas, Objetos 3D y Datos)** · Vuelos satelitales reales con siluetas neón y pines geo-anclados cuadro a cuadro (`buscar_silueta_mapa.py` + `mapa_pro.mjs`), modelos 3D en Blender/`Three.js` **solo para objetos, arquitectura o escalas** (jamás humanos actuando) y gráficas animadas limpias (`Manim CE` / `visual_engine`).
5. **Cámara Real + Gráficos (A-roll y Prédicas)** · Persona hablando a cámara con bokeh óptico real (`RVM FP16` / `SAM 2.1`), limpieza de silencios y audio, subtítulos en zona segura y evidencia, documentos, notas o mapas integrados a su lado sin tapar el rostro. Incluye recorte de charlas y prédicas largas.

## Los 5 Look Packs de Dirección de Arte (`herramientas/visual_engine/look_packs.py`)

| Look Pack | Tipografías principales | Estética y transición base | Ideal para |
|---|---|---|---|
| `codice_sacro` | Cinzel · Cormorant · Plus Jakarta | Historia antigua y temas bíblicos, obsidiana y oro · `cortina_luz` | #1, #2, #3 |
| `prensa_archivo` | Playfair Display · Lora · JetBrains Mono | Prensa investigativa, carbón cálido, papel y rojo editorial · `zoom_snap` | #3, #2, #5 |
| `radar_tecnico` | Space Grotesk · Plus Jakarta · JetBrains Mono | Geopolítica, mapas, ciencia y datos, azul abismo y cian táctico · `whip_izq` | #4 |
| `editorial_claro` | Playfair Display · Plus Jakarta · JetBrains Mono | Luz de día, marfil limpio, grafito y terracota editorial · `crossfade` | #1, #3, #4 |
| `impacto_viral` | Archivo Black · Montserrat · Plus Jakarta | Ritmo rápido, A-roll y ganchos de retención, antracita y naranja · `zoom_snap` | #5, #1, #2 |

## Reglas obligatorias de veracidad, economía visual y recursos

- **Prohibido:** dibujar personajes humanos en `<svg>` por código y usar humanos 3D generados por código en Blender para narrativa dramática.
- **Fact-Check Visual obligatorio (`hechos.json -> realidad_visual`):** antes de producir, define `que_hay` y `que_no_hay`. `herramientas/verificar_recursos.py` bloquea cualquier contradicción.
- **Stop Gate de recursos faltantes:** si falta una foto, obra, clip o modelo 3D fiel, el flujo se detiene y presenta opciones verificadas sin improvisar ni sustituir por texto plano.
- **Mapas sin desfase ni zonas irreconocibles:** todo mapa en movimiento proyecta sus pines cuadro a cuadro (`mapa_pro.mjs`) y marca la zona con silueta GeoJSON neón real (`buscar_silueta_mapa.py`).
- **Cobertura mínima real:** el estilo elegido (`estilo: 1..5`) debe cubrir al menos el **50 %** del contenido sin cierre (`minimo_visual`).
- **Economía visual y cero redundancia:** en `9:16` con subtítulos activos, nunca repitas en pastillas o tarjetas lo que ya dice la voz/subtítulo; deja la escena protagonista (`75–85 %` limpia) y limita el texto extra a `0–1` ancla ultracorta (`≤ 4` palabras) y máximo `1` objeto de datos (`≤ 18` palabras) en todo el Short. En `16:9` sin subtítulos se admiten hasta `2` pastillas limpias y objetos diegéticos por acto.
- **Tipografía plana (`"texto_2d"`):** solo bajo petición expresa del usuario.
