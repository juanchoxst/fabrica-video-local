---
name: predicas-lote-youtube
description: >-
  Pipeline 100 % local y sin quema de tokens para procesar en lote grabaciones OBS de cultos
  en Windows 11 (RTX 3070 8 GB VRAM / 16 GB RAM), recortar alabanza (incluyendo adoración suave
  y salto de anuncios) sin amputar ministración con piano, revisar 50+ cortes en 3 min vía
  reporte_revision.html offline, comprimir ligero a -14 LUFS con arreglo automático de audio
  mono L/R y publicar manual (fichas .txt) u opcionalmente vía YouTube Data API v3 (~15/día).
---

# Prédicas en Lote OBS → MP4 Listos (+ Subida Manual u Opcional API v3)

## Reglas de Oro Anti-Quema de Tokens (Codex / Gemini en VS Code)
1. **Ejecuta subcomandos CLI directos (`herramientas/predicas_lote.py`)** con `--silencioso` en lotes grandes (3 líneas en consola; el log completo queda en `proyectos/<lote>/ultimo_proceso.log`).
2. **Consulta solo `estado`** (`python -B herramientas/predicas_lote.py estado`): muestra primero los vídeos con alertas `[!]` para que no pierdas tokens revisando los que ya están limpios.
3. **Revisa 50 cortes en 3 minutos SIN abrir VLC ni gastar tokens:** abre `proyectos/<lote>/reporte_revision.html` en Edge/Chrome (2 miniaturas JPEG + 2 micro-audios de 8 s de inicio/fin + frases Whisper), corrige solo alertas en `plan_predicas.csv` y corre `importar-plan`.
4. **0 LLMs de pago:** detector acústico v2 (modulación silábica 3–6 Hz + flujo espectral + pre-énfasis vocal) + Whisper parcial GPU (solo bordes + tramo inicial) + catálogo de los 66 libros bíblicos en español.
5. **Privacidad:** todo el lote (`estado_predicas.sqlite`, `plan_predicas.csv`, `reporte_revision.html`, `predicas_config.json`, credenciales y `renderizados/`) vive siempre dentro de `proyectos/<lote>/` (fuera de Git).

## Instalación Liviana (PC de la iglesia · RTX 3070 8 GB / 16 GB RAM)
```powershell
# Perfil liviano (solo NumPy + YouTube API v3 opcional + verificación FFmpeg; sin Blender/Three.js/Manim/HF)
python herramientas/instalar.py predicas
# Opcional recomendado (bordes exactos + salto de anuncios + título/versículos locales en GPU)
python herramientas/instalar.py whisper
```

## Flujo Prioritario ("Recortar y comprimir TODO primero; subir manual o por API después")

### Paso 1 — Inicializar lote
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas init-config --carpeta-entrada "D:/Grabaciones_OBS" --canal "Nombre del Canal"
```

### Paso 2 — Escanear grabaciones OBS (fechas reales anti-remux + dedup SHA-256 rápida)
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas escanear
```
- Prioridad: `ffprobe` → nombre OBS → `mtime`. Si detecta un **remux tardío** (`ffprobe` posterior al sello nativo OBS `YYYY-MM-DD HH-MM-SS` por > 1 día), conserva automáticamente la fecha real del nombre OBS y emite alerta informativa.

### Paso 3 — Analizar en lote + generar `reporte_revision.html`
```powershell
# Completo (DSP v2 + Whisper parcial GPU + salto automático de anuncios/ofrenda + reporte HTML)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar --silencioso

# O más rápido (modelo medium o sin GPU)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar --modelo-whisper medium --silencioso
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar --sin-whisper --silencioso
```

### Paso 4 — Revisar en `reporte_revision.html` + `plan_predicas.csv` e importar aprobaciones
1. Abre `proyectos/lote_predicas/reporte_revision.html` en tu navegador y pulsa **"Solo Alertas [!]"** para verificar visual y auditivamente los bordes en segundos.
2. Ajusta cualquier fecha/corte/título en `proyectos/lote_predicas/plan_predicas.csv` (pon `SI` en `aprobar` u `OMITIR`).
3. Importa:
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas importar-plan --aprobar-sin-alertas
```
*(Si editaste tiempos y quieres refrescar el HTML visual/auditivo antes de renderizar: `python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas preview --forzar`).*

### Paso 5 — Recortar y comprimir TODO primero (1 vídeo a la vez · NVENC 3-niveles · -14 LUFS)
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas renderizar --dry-run
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas renderizar --silencioso
```
- **Calidad y peso:** `ligero_hevc` (default 1080p30 HEVC NVENC, GOP `-g 120`, `-fps_mode cfr`, micro-fades 0.35 s/0.5 s, ~250–450 MB por 45 min), `compatible_h264` o `ultra_ligero` (720p30 + audio 96k). Escalera inteligente `NVENC full → NVENC seguro → CPU`.
- **Rescate de consola de iglesia:** detecta automáticamente audio grabado solo en canal L o R y lo centra a dual-mono antes de normalizar a `-14.0 LUFS`.
- **Comprobación de espacio libre:** valida espacio en disco antes de arrancar. Si un vídeo falla, reintenta solo fallos con `--reintentar-errores`.
- **Listo para subida manual:** genera junto a cada MP4 su ficha `<video>.txt` (Título / Descripción / Etiquetas) y `renderizados/LISTA_SUBIDA_MANUAL.csv`.

### Paso 6A — Subida MANUAL en YouTube Studio (sin API ni Google Cloud)
1. Arrastra los MP4 desde `proyectos/lote_predicas/renderizados/` y pega título/descripción desde `<video>.txt` (o botones de 1 clic en `reporte_revision.html`).
2. Registra los ya subidos en SQLite (opcional `--limpiar` para liberar espacio borrando SOLO esos MP4, jamás crudos OBS):
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas marcar-subido --ids 1-10 --limpiar
```

### Paso 6B — Subida OPCIONAL por YouTube Data API v3 (~15/día)
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --privacidad unlisted --dry-run
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --privacidad unlisted --limpiar-al-subir
```

### Paso 7 — Monitoreo y limpieza segura
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas estado
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas limpiar --cache           # simula
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas limpiar --cache --aplicar # ejecuta
```
