# Fábrica de Vídeo Local (Windows + GPU)

[![CI · Auditoría y Tests](https://github.com/juanchoxst/fabrica-video-local/actions/workflows/ci.yml/badge.svg)](https://github.com/juanchoxst/fabrica-video-local/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/juanchoxst/fabrica-video-local?label=release)](https://github.com/juanchoxst/fabrica-video-local/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/Platform-Windows%2011%20%2B%20GPU-0078D6)

> Motor **100 % local** de producción audiovisual en movimiento real y 3D (`30 fps`, `9:16` Shorts/Reels y `16:9` YouTube 4K), diseñado para trabajar tanto manualmente como asistido por agentes IA (Antigravity, Claude Code, Codex, Cursor).

Combina **Three.js (`motion-3d`)**, **HyperFrames Pro + GSAP 3.15**, **Blender 5.3 + Sculta**, **Manim CE**, **cartografía satelital neón (`MapLibre GL`)**, **voz humana limpia / Whisper CUDA / mezcla `-14.0 LUFS`**, **mejora de cámara A-roll con GPU** y exportación directa a **DaVinci Resolve (FCPXML 1.9)** — con QA determinista sin IA y aislamiento estricto de datos privados.

---

## Arquitectura del estudio

Consulta el mapa completo de módulos en [`herramientas/INDICE_ARQUITECTURA.md`](herramientas/INDICE_ARQUITECTURA.md).

| Capa | Componentes incluidos | Qué hace |
| :--- | :--- | :--- |
| **Agentes IA (11 Skills)** | `.agents/skills/*` + `GEMINI.md` | Guiones de alta retención, 2 STOP GATES, anti-slop, dirección de arte, lote de prédicas y flujos paso a paso |
| **Motion 3D (Three.js)** | `.agents/skills/motion-3d/` | Render MP4 3D en código con 11 estilos de plató, bokeh, bloom, `ctx.personaje` y guardia térmica |
| **Audio & Voz (`-14 LUFS`)** | `audio_humano_pro.py`, `whisper/`, `limpieza_voz/`, `mezcla_audio/`, `qwen-tts/` | Limpieza UVR, recorte de silencios, Whisper palabra a palabra, ducking y mastering profesional |
| **Cámara Real & Prédicas** | `reencuadre_inteligente.py`, `lote_clips.py`, `predicas_lote.py` + `predicas_youtube/`, `mejora-aroll/` | Seguidor de rostros 16:9→9:16 (YuNet CPU + NVENC), lote de clips, pipeline masivo OBS → MP4 (`reporte_revision.html` offline, DSP v2 anti-alabanza, salto de anuncios, arreglo mono L/R, 66 libros bíblicos, NVENC 3-niveles `-14 LUFS`, fichas manuales `.txt` y subida opcional API v3), limpieza de retakes, bokeh RVM y SAM 2.1 |
| **Mapas & Vídeo Real** | `buscar_silueta_mapa.py`, `mapa_pro.mjs`, `buscar_video_real.py`, `buscar_evidencia.py` | Polígonos GeoJSON neón con pines geo-anclados, clips CC0/Pexels y museos CC0 |
| **Composición & Montaje** | `hyperframes/`, `visual_engine/`, `exportar_davinci.py` | Subtítulos V3 sin caja (`cine_editorial`), 4 Look Packs, render GPU y FCPXML 1.9 para DaVinci |
| **3D PBR & Datos** | `blender_*.py`, `sculta_prop.py`, `manim/grafica_pro.py`, `profundidad_3d.py` | Props hero PBR con lookdev y Motion Blur, gráficas Manim y puentes 2.5D GPU |
| **QA, Térmica y Seguridad** | `Estudio.cmd`, `gestor.py`, `_gpu_guard.py`, `qa_local.py`, `auditar_repo.py`, `candado_nucleo.py` | Panel visual local, cola/guardia térmica GPU, zonas seguras UI, QA 0 tokens, auditoría pre-commit y candado Solo Lectura + SHA-256 |

---

## Los 4 Formatos Oficiales y 4 Look Packs

Fuente única viva: [`recursos/catalogo_estilos/catalogo_maestro.json`](recursos/catalogo_estilos/catalogo_maestro.json), [`documentacion/ESTILOS.md`](documentacion/ESTILOS.md) y el mezclador visual [`recursos/catalogo_estilos/mezclador.html`](recursos/catalogo_estilos/mezclador.html).

1. **`#1` · Documental / Explicador en Movimiento Real:** voz humana o A-roll + clips reales (`buscar_video_real.py`) + mapas neón (`mapa_pro.mjs`) + documentos primarios resaltados.
2. **`#2` · Narrativa Visual Cinematográfica:** clips de vídeo reales (o planos hero expresamente autorizados) + museos CC0 con micro-relieve (`escena_25d_cine.py --modo relieve`).
3. **`#3` · Animación 100 % Local:** Three.js (`motion-3d`, 10 estilos de plató), Blender 5.3 + Sculta + assets CC0, Manim CE o profundidad 2.5D GPU sobre arte propio / museos CC0 (sin generadores online salvo permiso expreso).
4. **`#4` · Cámara Real + Gráficos y Prédicas:** presentador a cámara con limpieza automática de silencios, bokeh RVM FP16 / SAM 2.1, subtítulos V3 sin caja (`cine_editorial`) y recorte de prédicas largas 16:9 → 9:16.

**4 Look Packs oficiales:** `editorial_claro` · `prensa_archivo` · `codice_sacro` · `radar_tecnico`.

---

## Instalación rápida (Windows 11 64-bit)

### 1. Requisitos del sistema
- **Windows 11 64-bit** (recomendado: GPU NVIDIA con CUDA 12.8+ y ≥ 8 GB VRAM; los módulos CPU/Three.js también funcionan sin CUDA).
- **Python 3.12**, **Node.js LTS**, **Google Chrome**, **FFmpeg/ffprobe** y **Git**.
- Opcionales según formato: **DaVinci Resolve 18–21**, **Blender 5.3**, **yt-dlp**.

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Google.Chrome
winget install -e --id Gyan.FFmpeg
winget install -e --id yt-dlp.yt-dlp
```

### 2. Clonar y preparar la base
```powershell
git clone https://github.com/juanchoxst/fabrica-video-local.git
cd fabrica-video-local

# Activar hook de seguridad (auditoría de privacidad + 77 tests antes de cada commit)
git config core.hooksPath .githooks

# Instalar entorno base (HyperFrames, GSAP + plugins, Three.js, 16 fuentes OFL, OpenCV, Playwright)
python herramientas/instalar.py base
python herramientas/instalar.py motion3d
python herramientas/instalar.py estado
```

*(También puedes abrir `Instalar.cmd` para usar el instalador guiado paso a paso).*

### 3. Módulos opcionales
```powershell
python herramientas/instalar.py predicas  # Perfil liviano OBS -> YouTube (solo NumPy + YouTube API v3 + FFmpeg)
python herramientas/instalar.py audio     # Mastering -14 LUFS (Pedalboard + pyloudnorm)
python herramientas/instalar.py whisper   # Subtítulos palabra por palabra / refinamiento de prédicas (Faster-Whisper)
python herramientas/instalar.py voz       # Clonación vocal local Qwen3-TTS (CUDA)
python herramientas/instalar.py limpieza  # Limpieza de eco/ruido neuronal (UVR / audio-separator)
```

### 4. Personalización local (nunca se sube a Git)
- **Marcas propias:** copia `herramientas/marcas.ejemplo.json` a `herramientas/marcas.json` y define tus perfiles de canal/cliente (o usa `--marca ninguna`).
- **Términos privados:** opcionalmente crea `.privacidad_local.txt` en la raíz (1 término regex por línea) para que `auditar_repo.py` bloquee cualquier commit con nombres/marcas privadas.
- **Protección del núcleo contra ediciones accidentales de agentes:**
  ```powershell
  python -B herramientas/candado_nucleo.py bloquear
  ```

---

## Ejemplo rápido de flujo

```powershell
$p = "proyectos/mi_video"

# 1. Voz humana real (UVR opcional + recorte de silencios + master + Whisper)
python herramientas/audio_humano_pro.py --entrada "$p/voz_cruda.wav" --proyecto $p --limpiar dereverb

# 2. Clips reales en movimiento (CC0 / Archive / Wikimedia / Pexels)
python herramientas/buscar_video_real.py --buscar "city night traffic" --limite 6

# 3. Escena 3D local en Three.js (boceto rápido y render final MP4)
python .agents/skills/motion-3d/motor/hacer.py "$p/motion_3d/escena.js" --boceto
python .agents/skills/motion-3d/motor/hacer.py "$p/motion_3d/escena.js" --formato 9:16

# 4. Ensamble en DaVinci Resolve (FCPXML 1.9 + SRT) o render directo en HyperFrames
python herramientas/exportar_davinci.py --proyecto $p
python herramientas/administrar.py render --proyecto mi_video --hf hf_video --formato short

# 5. Lote masivo de grabaciones OBS de cultos -> MP4 listos (subida manual o API v3)
python herramientas/predicas_lote.py --lote proyectos/lote_predicas init-config --carpeta-entrada "D:/Grabaciones_OBS"
python herramientas/predicas_lote.py --lote proyectos/lote_predicas escanear
python herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar --silencioso
# (Revisa cortes en 3 min abriendo proyectos/lote_predicas/reporte_revision.html y ajusta plan_predicas.csv)
python herramientas/predicas_lote.py --lote proyectos/lote_predicas importar-plan --aprobar-sin-alertas
python herramientas/predicas_lote.py --lote proyectos/lote_predicas renderizar --silencioso
# Subida manual (con <video>.txt) -> marcar-subido --ids 1-10 --limpiar
# O subida opcional por API v3 (~15/día):
python herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --privacidad unlisted
```

Panel interactivo diario:
```powershell
Estudio.cmd
```

---

## Seguridad, pruebas y calidad

- **Lista blanca estricta en `.gitignore` (`*`):** Git jamás rastrea `proyectos/`, bancos de voz, modelos IA, entornos `.venv/`, `node_modules/` ni `marcas.json`.
- **Auditoría automatizada:** `python -B herramientas/auditar_repo.py --todo` verifica cero secretos (incluyendo `GOCSPX-*`, OAuth JSON y SQLite), cero binarios pesados y cero fugas privadas.
- **Pruebas unitarias:**
  ```powershell
  python -B -m unittest discover -s herramientas -p "test_*.py" -v
  ```

---

## Licencia y créditos

Creado por **[@juanchoxst](https://github.com/juanchoxst) (Juda Services)**.

Distribuido bajo licencia **MIT** — consulta [`LICENSE`](LICENSE). Eres libre de usarlo, adaptarlo y redistribuirlo en proyectos personales o comerciales **conservando el aviso de copyright y atribuyendo el crédito a `@juanchoxst`**.
