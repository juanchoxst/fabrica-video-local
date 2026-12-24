# Revisores Visuales y Método del Piloto (Adaptado de `estilo-zelva`)

Aplicable a los **5 Estilos Reales** del estudio (Cine Ilustrado 2.5D, Cine Híbrido con Vídeo, Documental de Archivo y Museo, Explicador Técnico y Cámara Real + Gráficos).

## 1. Regla del Piloto Primero (10–15 s)
Antes de producir o renderizar un vídeo completo de 45–90 s en escenas complejas (objetos 3D PBR o montajes híbridos exigentes):
1. Produce únicamente los **primeros 10–15 s** (incluyendo el gesto o transición más difícil).
2. Pasa el piloto por `qa_local.py`, `qa_referencia.py` y las dos revisiones de abajo.
3. Solo cuando el piloto queda aprobado se escala el resto del vídeo.

## 2. Generación de evidencias en 0 tokens (`qa_referencia.py`)

```powershell
# 1. Medir estilo visual contra una referencia externa (MP4 o carpeta de PNGs)
herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py medir proyectos/MI_VIDEO/piloto.mp4 --referencia ruta/referencia.mp4 --salida proyectos/MI_VIDEO/medidas_estilo.json

# 2. Comparativa lado a lado en segundos clave (Referencia | Nuestro)
herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py comparar ruta/referencia.mp4 proyectos/MI_VIDEO/piloto.mp4 --pares 0:0,3:3,8:8 --salida proyectos/MI_VIDEO/comparativas

# 3. Hojas de contacto neutras (sin nombres ni pistas) para Lectura Ciega
herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py hoja-ciega proyectos/MI_VIDEO/piloto.mp4 --salida proyectos/MI_VIDEO/revision_ciega --paso 0.5

# 4. Decupagem cuadro a cuadro de una referencia (flujo óptico, cortes y paleta)
herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py decupar ruta/referencia.mp4 --salida proyectos/MI_VIDEO/decupagem_ref.csv
```

## 3. Revisor A — Lector Ciego (`invoke_subagent` sin guion ni contexto)
Evalúa si el vídeo **se entiende sin sonido ni guion** y si la emoción final coincide con la intención.

- **Entrada permitida:** únicamente las imágenes dentro de `revision_ciega/hojas_neutras/hoja_*.png` y 2–3 preguntas neutras (*"¿Qué ocurre entre el cuadro 4 y el 9?"*, *"¿Qué transmite el final en una palabra?"*).
- **Prohibido pasar:** guion, título del proyecto, subtítulos, `hechos.json` o la intención deseada.
- **Prompt base para el subagente:**
  > Eres un espectador que nunca ha visto este vídeo. No leas ningún otro archivo del proyecto. Abre únicamente las hojas de contacto numeradas que te paso y responde:
  > 1. **Primera impresión (3 líneas)** antes de hacer zoom.
  > 2. **Qué pasa en orden**, citando los números de cuadro (`#1`, `#2`...).
  > 3. **Qué emoción o idea deja el final** (en 1 palabra + por qué).
  > 4. **Los 3 fallos o cosas raras más fuertes** (sobrecarga de cuadros/texto que obliga a leer en vez de mirar la escena, texto redundante con subtítulos, pines de mapa corridos durante el zoom o zonas verdes sin silueta neón identificable, manos/contactos raros, choques con subtítulos, saltos bruscos, evidencia confusa).
- **Criterio de rechazo:** si la idea central o la palabra final no coinciden con lo que buscaba el vídeo, el plano vuelve a corrección antes de renderizar la entrega final.

## 4. Revisor B — Juez de Estilo (siempre contra referencia externa)
Compara tu piloto contra la **referencia elegida** (nunca contra un vídeo viejo tuyo, para no heredar defectos).

- **Entrada:** las comparativas generadas por `qa_referencia.py comparar`, el JSON de `qa_referencia.py medir` y el `Look Pack` elegido.
- **Prompt base para el subagente:**
  > Compara las imágenes lado a lado (izquierda = referencia, derecha = nuestro piloto) y las métricas de `medidas_estilo.json`. Evalúa con nota `0–10`:
  > 1. Paleta, brillo y contraste (sin hundir sombras ni quemar luces).
  > 2. Tipografía, economía visual (0 redundancia con subtítulos, máx. 0–1 ancla breve en `9:16`), márgenes móviles y zona segura de subtítulos.
  > 3. Movimiento de cámara, cortes y ritmo (sin planos muertos).
  > 4. Coherencia material/trazo/profundidad (en 3D/Cel 3D).
  > Devuelve: nota global, las **3 correcciones concretas de mayor impacto** (parámetro actual → valor objetivo) y qué partes ya están al nivel para no tocarlas.
