---
name: predicas-lote-youtube
description: >-
  Pipeline 100 % local y sin quema de tokens para procesar en lote grabaciones OBS de cultos
  en Windows 11 (RTX 3070 8 GB VRAM / 16 GB RAM), recortar alabanza automáticamente (solo predicador),
  detectar fechas reales OBS, extraer versículos y títulos sin LLMs de pago, comprimir ligero a -14 LUFS
  y subir por cupos diarios (~15/día) vía YouTube Data API v3 desde VS Code con Codex o Gemini.
---

# Prédicas en Lote OBS → YouTube (0 Quema de Tokens)

## Reglas de Oro Anti-Quema de Tokens (Codex / Gemini en VS Code)
1. **Ejecuta subcomandos CLI directos (`herramientas/predicas_lote.py`)** — jamás escribas scripts ad-hoc ni pegues transcripciones enteras o logs largos de FFmpeg al chat.
2. **Consulta solo `estado` compacto** (`python -B herramientas/predicas_lote.py estado`) para saber cuántos vídeos hay en cada estado y si existen alertas.
3. **Revisa y edita `plan_predicas.csv` en Excel o VS Code** (toma ~1 minuto revisar fechas, `inicio_mmss`/`fin_mmss`, alertas de alabanza, versículo y título) y luego corre `importar-plan`.
4. **0 LLMs de pago para títulos o versículos:** el extractor local (`biblia_titulos.py`) cubre los 66 libros de la Biblia en español + anuncios hablados de Whisper parcial (solo bordes + primeros ~8 min; nunca transcribe cultos enteros de 2 h).
5. **Seguridad y privacidad:** todo el lote (`estado_predicas.sqlite`, `plan_predicas.csv`, `predicas_config.json`, `client_secret.json`, `token_youtube.json`, `renderizados/`) vive **siempre** dentro de `proyectos/<lote>/` (fuera de Git).

## Instalación Liviana (PC de la iglesia · RTX 3070 8 GB / 16 GB RAM)
No hace falta instalar Blender, Three.js, Manim ni HyperFrames:
```powershell
# 1. Perfil liviano (solo NumPy + YouTube Data API v3 + verificación FFmpeg)
python herramientas/instalar.py predicas

# 2. Opcional recomendado (refinamiento de bordes + título/versículos con Whisper local GPU)
python herramientas/instalar.py whisper
```

## Flujo Operativo ("Recortar todo primero, subir ~15/día al final del día")

### Paso 1 — Inicializar lote y colocar credenciales OAuth
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas init-config --carpeta-entrada "D:/Grabaciones_OBS" --canal "Canal de Predicas"
```
- Opcional: edita `proyectos/lote_predicas/predicas_config.json` para activar `intro_video`, `cierre_video`, `logo_png`, `lower_third_activo` o `mostrar_fecha_overlay`.
- Para subir a YouTube: guarda `client_secret.json` (OAuth 2.0 App de escritorio de Google Cloud) en `proyectos/lote_predicas/credenciales/client_secret.json`.

### Paso 2 — Escanear grabaciones OBS (fechas reales + deduplicación SHA-256 rápida)
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas escanear
```
- Prioridad de fecha real: `(1) ffprobe creation_time/date (zona local)` → `(2) fecha en nombre OBS` → `(3) mtime`.
- Si `ffprobe` difiere del nombre OBS en más de 1 día (remux tardío), marca `alerta_fecha` para revisión rápida.

### Paso 3 — Analizar en lote (quitar alabanza inicial/final + título + versículos)
```powershell
# Con Whisper parcial GPU (bordes + primeros ~8 min, libera 100 % VRAM al terminar cada vídeo)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar

# Modo ultrarrápido sin GPU (solo detector acústico)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas analizar --sin-whisper
```

### Paso 4 — Revisar `plan_predicas.csv` e importar aprobaciones
1. Abre `proyectos/lote_predicas/plan_predicas.csv` en Excel o VS Code.
2. Revisa filas con `alerta_fecha` o `alerta_alabanza`; corrige `fecha_grabacion`, `inicio_mmss`, `fin_mmss` o `titulo_final` si hace falta; pon `SI` en `aprobar` (o `OMITIR` para descartar).
3. Importa:
```powershell
# Importar ediciones manuales (y opcionalmente aprobar automáticamente todas las filas sin alertas)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas importar-plan --aprobar-sin-alertas
```

### Paso 5 — Comprimir todo primero (1 vídeo a la vez · NVENC HEVC · -14 LUFS)
```powershell
# Simular primero
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas renderizar --dry-run

# Renderizar todo lo aprobado (perfil ligero_hevc: ~350-550 MB por 45 min en RTX 3070)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas renderizar
```
- Perfiles disponibles (`--perfil`): `ligero_hevc` (default 1080p30 HEVC NVENC), `compatible_h264` (1080p30 H.264), `ultra_ligero` (720p30 HEVC para internet lento). Fallback automático a CPU si no hay NVENC.

### Paso 6 — Subir por cupos diarios (~15/día al final del día)
```powershell
# Simulación previa (sin gastar cuota)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --privacidad unlisted --dry-run

# Subida real (deduplicación automática contra playlist uploads del canal + resumable 8 MiB)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --privacidad unlisted --limpiar-al-subir

# Con programación escalonada (publishAt UTC automático -> privacyStatus=private)
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas subir --limite 15 --programar-desde "2026-05-01 19:00" --cada-horas 24
```
- Si aparece `uploadLimitExceeded`, el lote se pausa en limpio dejando los pendientes en `RENDERED` para continuar al día siguiente.
- Si Google Cloud OAuth está en modo **Testing**, el token caduca cada **7 días**: borra `token_youtube.json` y vuelve a correr `subir` (o publica la pantalla de consentimiento OAuth).

### Paso 7 — Monitoreo compacto y limpieza segura
```powershell
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas estado
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas limpiar           # simula
python -B herramientas/predicas_lote.py --lote proyectos/lote_predicas limpiar --aplicar # borra SOLO MP4 ya subidos (jamás crudos OBS)
```
