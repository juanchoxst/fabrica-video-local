# Historial local por vídeo

Usa un proyecto por vídeo. Los scripts guardan eventos en proyectos/NOMBRE/produccion.jsonl. Cada línea es un evento JSON con hora UTC, fase e identificador. Los cierres añaden duración en segundos, resultado y datos disponibles. Una operación interrumpida puede quedar solo con el evento inicial. La fecha y el identificador permiten distinguir ejecuciones sin duplicar el MP4.

## Consulta sin IA
Abre `Estudio.cmd` (opción 4 o `Estudio.cmd historial`) y elige el proyecto por número. Para ver todos los datos abre el archivo JSONL en un editor. También puedes usar `python herramientas/registro.py proyectos/NOMBRE`. La revisión manual local no llama a modelos. Leer el archivo con una IA sí puede consumir tokens. Para desactivar la escritura en una consola PowerShell usa `$env:ESTUDIO_LOG='0'`. Reactívala con `$env:ESTUDIO_LOG='1'`.

## Cobertura
- En la línea de comandos se registran el montaje guardado, la preparación de la base, la composición, los scripts de voz, mezcla, transcripción, subtítulos y los controles técnico y visual. El resumen de composición incluye motores, componentes, tiempos y avisos. La locución por bloques cuenta reutilizaciones y bloques pendientes.
- El exportador registra el formato, la fase alcanzada, el tiempo de render, el tamaño y la huella SHA-256 cuando se valida la salida. El control de MP4 aporta resolución, fps, duración, peso, volumen y conteos de segmentos negros o congelados. Los intentos fallidos registran clase de error y código cuando existe.
- El registro se genera cuando las rutas de entrada o salida reconocidas apuntan a un proyecto local existente. Se admiten tanto `--plan ruta` como `--plan=ruta` y lo mismo para las demás opciones de ruta. Las consultas --dry-run no escriben eventos. Las aplicaciones externas, llamadas directas a FFmpeg o Blender y ediciones manuales fuera de los scripts quedan fuera. El archivo no registra conversaciones, razonamiento, consumo de tokens, contraseñas, texto del guion, muestras de voz ni la salida completa de consola. No publiques los registros.
- Para evitar solapamientos, no ejecutes dos renders al mismo tiempo. La revisión de densidad y huecos solo examina la planificación. No garantiza legibilidad ni continuidad de los fotogramas finales.

## Diseño
En tomas.json o plan_escenas.json se puede elegir el campo paleta con oceano, marfil, tinta o glaciar. Afecta a los ocho paneles editoriales. Un panel puede sobrescribir la paleta desde params y definir acento hexadecimal. Se exige un contraste mínimo calculado de 4,5 a 1 en ambos extremos del degradado. El valor predeterminado es oceano. Las demás composiciones conservan su propio diseño.

Los paneles diferencian títulos, capítulos, citas, comparaciones, porcentajes, barras, secuencias e imágenes mediante composición, tipografía y movimiento. La vista horizontal coloca la comparación en dos columnas cuando hay ancho suficiente. Prueba textos reales en ambos formatos y comprueba la zona de subtítulos antes de aprobar el render.

Consulta [las siete rutas](ESTILOS.md). En entregas se registra el estilo y la cobertura comprobada. Si nvidia-smi está disponible, se muestrea la GPU 0 durante voz, transcripción y entrega cada dos segundos. gpu_equipo muestra máximos observados del equipo completo, no energía ni consumo exclusivo del proceso. Desactiva con ESTUDIO_GPU=0. `Estudio.cmd cache` incluye fotogramas f0000.png y similares de frames-NOMBRE en clips_3d solo si existen el MP4 posterior y el JSON de coordenadas correspondiente. Revisa antes de confirmar.
