# Fábrica de Vídeo Local (Windows + GPU)

Motor local de producción de vídeo determinista sobre **HyperFrames** (`30 fps` directo a MP4, `9:16` Shorts/Reels y `16:9` YouTube 4K), con verificación de hechos y realidad visual, arte CC0 de museos y archivos públicos, paralaje 2.5D nativo con óptica 35 mm, mapas satelitales reales con siluetas neón, objetos 3D PBR en Blender 5.3 / Three.js, QA automatizado sin IA y aislamiento total de datos personales.

---

## 1. Instalación rápida (Windows 11 64-bit)

Requisitos del sistema: Python 3.12, Node.js LTS, Google Chrome y FFmpeg/ffprobe.

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Google.Chrome
winget install -e --id Gyan.FFmpeg
python herramientas/instalar.py base
python herramientas/instalar.py estado
```

`Instalar.cmd` instala la base (HyperFrames, GSAP, Three.js, fuentes con verificación SHA-256 y entorno OpenCV) en `%LOCALAPPDATA%/FabricaVideo/runtime-v1`.

### Módulos opcionales
```powershell
python herramientas/instalar.py audio       # Mastering -14 LUFS (Pedalboard + pyloudnorm)
python herramientas/instalar.py whisper     # Transcripción palabra por palabra (Faster-Whisper)
python herramientas/instalar.py voz         # Clonación local Qwen3-TTS (CUDA 12.8)
```

Para Qwen3-TTS, coloca `sox.exe` con sus DLL en `herramientas/sox/sox-14.4.2` o en el `PATH` y comprueba con `python herramientas/qwen-tts/sox_local.py`. En equipos con GPU NVIDIA, `Faster-Whisper` también puede compartir el mismo entorno CUDA de `qwen-tts` para evitar duplicar librerías CUDA.

---

## 2. Flujo de producción (5 Estilos Reales + 5 Look Packs)

Fuente única de verdad: [`recursos/catalogo_estilos/catalogo_maestro.json`](recursos/catalogo_estilos/catalogo_maestro.json), [documentacion/ESTILOS.md](documentacion/ESTILOS.md) y el [mezclador](recursos/catalogo_estilos/mezclador.html).

1. **Cine Ilustrado 2.5D** (`estilo: 1`): fotogramas hero ilustrados bajo dirección de arte coherente animados en 2.5D real (`paralaje_nativo_25d.py` / `escena_25d_cine.py`) + acabado 35 mm (`acabado_cine.py`) + objetos simbólicos 3D puntuales o diegéticos de datos (`narrativa_2d.py`).
2. **Cine Híbrido con Vídeo** (`estilo: 2`): integra clips de vídeo propios, de archivo o autorizados junto con planos puente en 2.5D, objetos simbólicos 3D en Blender y acabado unificado en HyperFrames.
3. **Documental de Archivo y Museo** (`estilo: 3`): obras maestras y grabados CC0 de museos (`buscar_evidencia.py --fuente museos`: Cleveland, Art Institute of Chicago, Wikimedia, NASA, Archive) animados en relieve 2.5D + expedientes, documentos resaltados, notas y mapas satelitales.
4. **Explicador Técnico (Mapas, Objetos 3D y Datos)** (`estilo: 4`): vuelos satelitales reales con siluetas neón y pines geo-anclados cuadro a cuadro (`buscar_silueta_mapa.py` + `mapa_pro.mjs`), objetos/arquitectura/escalas 3D en Blender/`Three.js` y gráficas (`Manim CE` / `visual_engine`).
5. **Cámara Real + Gráficos (A-roll y Prédicas)** (`estilo: 5`): presentador a cámara con bokeh óptico (`RVM FP16` / `SAM 2.1`), limpieza de silencios/audio, subtítulos y gráficos laterales sin tapar el rostro.

**5 Look Packs oficiales (`look_pack`):** `codice_sacro` · `prensa_archivo` · `radar_tecnico` · `editorial_claro` · `impacto_viral`.

```powershell
$p = 'proyectos/mi_video'
python herramientas/buscar_evidencia.py --fuente museos --buscar "tema historico" --limite 6
python herramientas/hyperframes/kit_estudio/nuevo_proyecto_hf.py --dir "$p/hf_video" --marca ninguna --formato 9x16
python herramientas/preparar_montaje.py "$p/tomas.json" --hf "$p/hf_video" --guardar "$p/plan_escenas.json"
python herramientas/pipeline_incremental.py --proyecto $p --dry-run
python herramientas/estudio.py --proyecto $p
python herramientas/visual_engine/compilar.py --plan "$p/plan_escenas.json" --salida "$p/hf_video"
python herramientas/qa_local.py --hf "$p/hf_video"
.\Estudio.cmd previsualizar --proyecto "mi_video"
python herramientas/administrar.py render --proyecto mi_video --hf hf_video --formato short
```

Los vídeos finales se exportan de forma atómica a la carpeta hermana `<carpeta> - Exportaciones`.

---

## 3. Configuración local, privacidad y gestión Git

Este repositorio utiliza **defensa en profundidad** para trabajar siempre en una sola carpeta sin filtrar nunca datos privados a GitHub:

1. **`.gitignore` por lista blanca (`*`):** todo lo que no esté permitido explícitamente queda fuera de Git (`proyectos/`, voces, modelos, marcas locales, cachés, vídeos y binarios).
2. **Configuración local separada:** `herramientas/marcas.ejemplo.json` está versionado (`{"ninguna": {}}`). Crea tu copia privada `herramientas/marcas.json` (ignorada automáticamente por Git) si deseas perfiles de marca propios.
3. **Hook automático `.githooks/pre-commit`:** actívalo tras clonar con:
   ```powershell
   git config core.hooksPath .githooks
   ```
   Antes de cada commit ejecuta `python -B herramientas/auditar_repo.py --con-tests`, bloqueando rutas privadas, archivos > 2 MiB, binarios, credenciales, términos listados en `.privacidad_local.txt` (archivo local opcional ignorado por Git) y commits con pruebas rotas.
4. **En GitHub:** activa **Secret scanning** y **Push protection** en *Settings → Code security and analysis*.

---

## 4. Pruebas y mantenimiento

```powershell
python -B -m unittest discover -s herramientas -p "test_*.py" -v
python -B herramientas/auditar_repo.py --todo
```

- `Estudio.cmd`: **acceso único diario** con menú explicativo para abrir el Panel Visual (`Estudio.cmd gestor`), previsualizar (`Estudio.cmd previsualizar --proyecto "NOMBRE"`), abrir Exportaciones finales, ver historial, vaciar caché temporal o borrar proyectos en `proyectos/` **sin tocar jamás la carpeta externa de Exportaciones**.
- `Instalar.cmd`: solo para instalar o comprobar módulos del estudio en un equipo nuevo (`base`, `audio`, `whisper`, `voz`, `estado`).
