# Fábrica de Vídeo Local (Windows + GPU)

Motor local de producción audiovisual en **movimiento real** (`30 fps`, `9:16` Shorts/Reels y `16:9` YouTube 4K), combinando **DaVinci Resolve 21** (exportación directa FCPXML 1.9) y **HyperFrames Pro**, con voz humana limpia o clonada, mapas satelitales neón, clips de vídeo reales (Archive.org / Wikimedia / Pexels), A-roll con bokeh GPU, QA determinista sin IA y aislamiento estricto de datos privados.

---

## 1. Instalación rápida (Windows 11 64-bit)

Requisitos: Python 3.12, Node.js LTS, Google Chrome y FFmpeg/ffprobe.

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Google.Chrome
winget install -e --id Gyan.FFmpeg
python herramientas/instalar.py base
python herramientas/instalar.py estado
```

Módulos opcionales: `python herramientas/instalar.py audio | whisper | voz`.

---

## 2. Los 4 Formatos Oficiales y 4 Look Packs

Fuente única viva: [`recursos/catalogo_estilos/catalogo_maestro.json`](recursos/catalogo_estilos/catalogo_maestro.json), [documentacion/ESTILOS.md](documentacion/ESTILOS.md) y el [mezclador](recursos/catalogo_estilos/mezclador.html).

1. **Documental / Explicador en Movimiento Real (`estilo: 1`):** voz humana real (`audio_humano_pro.py`) o A-roll + clips reales en movimiento (`buscar_video_real.py`) + mapas neón (`buscar_silueta_mapa.py` + `mapa_pro.mjs`) + documentos primarios resaltados.
2. **Narrativa Visual Cinematográfica (`estilo: 2`):** clips de vídeo reales o generativos autorizados en planos hero emocionales + museos CC0 (`escena_25d_cine.py --modo relieve`) o puentes 2.5D.
3. **Animación (`estilo: 3`):** Motion Graphics 3D en Three.js (`motion-3d`, 10 estilos de plató), Ilustración 2.5D con profundidad GPU (`profundidad_3d.py` / `paralaje_nativo_25d.py`), Blender 5.3 PBR (`blender_lookdev_pro.py`) o Manim CE + GSAP Pro.
4. **Cámara Real + Gráficos y Prédicas (`estilo: 4`):** presentador a cámara con limpieza automática de silencios, bokeh RVM FP16 / SAM 2.1, subtítulos V3 sin caja (`cine_editorial`) y recorte viral de prédicas 16:9 → 9:16.

**4 Look Packs oficiales:** `editorial_claro` · `prensa_archivo` · `codice_sacro` · `radar_tecnico`.

```powershell
$p = 'proyectos/mi_video'
# 1. Voz humana real (UVR opcional + recorte silencios + master + Whisper CUDA)
python herramientas/audio_humano_pro.py --entrada "$p/voz_cruda.wav" --proyecto $p --limpiar dereverb
# 2. Clips reales en movimiento y mapas neón
python herramientas/buscar_video_real.py --buscar "topic footage" --limite 6
# 3. Ensamble en DaVinci Resolve 21 (FCPXML 1.9 + SRT) o directo en HyperFrames
python herramientas/exportar_davinci.py --proyecto $p
python herramientas/administrar.py render --proyecto mi_video --hf hf_video --formato short
```

---

## 3. Seguridad Git y Pruebas

- `.gitignore` en modo lista blanca estricta (`*`) + hook `.githooks/pre-commit` (`python -B herramientas/auditar_repo.py --todo`).
- Pruebas automatizadas: `python -B -m unittest discover -s herramientas -p "test_*.py" -v`
- Panel diario: `Estudio.cmd` (`Estudio.cmd gestor`, `Estudio.cmd previsualizar`, `Estudio.cmd limpiar`).
