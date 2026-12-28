---
name: guiones-y-retencion
description: >-
  Guiones en español de alta retención, auditoría de fact-check con realidad visual (`hechos.json`)
  y análisis de vídeos de referencia (`ingerir_youtube.py` + `qa_referencia.py`) antes de grabar voz.
---

# Guiones, Fact-Check Visual y Referencias

## 1. Formato y Ritmo
| Formato | Duración | Palabras | Ritmo visual |
| :--- | :--- | :--- | :--- |
| **Short rápido** | 40–55 s | 95–125 | Cambio visual cada `2.5–3.5 s` |
| **Mid-Short narrativo / documental** | 65–95 s | 145–210 | Cambio visual cada `3.5–5.5 s` |
| **YouTube 16:9** | 5–12 min | 750–1,800 | Cambio visual cada `4.5–7.0 s` |

- **1 sola tensión central por Short:** no metas 8 temas en 50 segundos. Por defecto para viralidad en Shorts/Reels/TikTok apunta a **42–55 s (`100–145` palabras)** salvo que se pida historia extensa.
- **Regla del Gancho Invertido (Paradoja Primero, `0–3 s`):** abre **SIEMPRE** con el hecho más chocante, la cifra más brutal o la contradicción central en los primeros 3 segundos — **PROHIBIDO enterrar el verdadero gancho o el mejor giro en el segundo 45–55** (si el espectador no se queda en el segundo 3, nunca verá el final). Nunca abras con *"Hola amigos"*, introducciones largas ni cronología tibia.
- **Regla de la Tijera (Cero Palabrería / Anti-Sermón):** cada frase debe durar **8–15 palabras máximo** y empujar la acción hacia adelante. Corta toda redundancia, repetición de moraleja o relleno retórico; si una frase se puede decir en la mitad de palabras con el doble de filo, córtala.
- **Sincronía verbo → imagen (con personas reales en pantalla):** cada bloque del guion especifica qué **acción física, persona/personaje o evidencia** ocurre en pantalla en ese instante. Si el guion habla de personas o multitudes, las escenas DEBEN mostrar personas (nunca escenarios vacíos).
- **Humanización oral (cero texto IA):** prohíbe *"En un mundo donde..."*, *"Cabe destacar..."*, *"Es fundamental..."*, *"Un viaje fascinante..."*, tríadas de adjetivos y frases de más de 25 palabras sin pausa.
- **Cierre congruente:** sobriedad total en tragedias reales (silencio + homenaje, cero *"déjamelo en los comentarios"*); pregunta conversacional específica en debate/divulgación.

## 2. Fact-Check y Realidad Visual (`hechos.json` — Obligatorio antes de STOP GATE #1)
1. Verifica cada fecha, cifra, nombre, ley, lugar y cita en **fuente primaria** (instituciones oficiales, prensa verificada, mapas reales).
2. En temas bíblicos: usa exclusivamente Biblia (RVR1960 / LBLA / NVI) y comentarios cristianos serios; **prohibido citar sectas**.
3. Guarda `proyectos/<p>/hechos.json` con el bloque obligatorio **`realidad_visual`** (validado por `herramientas/verificar_recursos.py`):
   ```json
   {
     "afirmaciones": [
       {"dato": "...", "fuente_primaria": "...", "verificado": true}
     ],
     "realidad_visual": [
       {
         "lugar": "Nombre del lugar/época",
         "que_hay": ["elementos reales verificados"],
         "que_no_hay": ["elementos imposibles o anacrónicos a bloquear"],
         "evidencia_primaria": ["clips/fotos/mapas/documentos concretos"]
       }
     ]
   }
   ```
4. **Cero improvisación:** si falta vídeo real, foto verificada o documento clave, decláralo en la lista de recursos de STOP GATE #1 para buscarlo con `buscar_video_real.py` / `buscar_evidencia.py` o pedírselo al usuario.

## 3. Análisis de Vídeo de Referencia (Solo si el usuario aporta una referencia)
- **Ingesta exprés de subtítulos YouTube (0 GPU):**
  `python herramientas/ingerir_youtube.py "<URL>" --salida-dir proyectos/<p>/referencia`
- **Decupagem cuadro a cuadro y comparación:**
  `herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py decupar referencia.mp4 --salida proyectos/<p>/decupagem.csv`
- Extrae solo el **método** (ritmo de cortes, duración media de plano, estructura de gancho, contraste lumínico), nunca copies texto ni branding ajeno.

## 4. Preparación del Guion para Voz (`guion.json`)
- Si el usuario graba voz humana (**recomendado**), entrega también el texto limpio numerado con marcas de pausa (`[pausa breve]`, `[énfasis]`) listo para leer en 3 minutos.
- Si se usa `Qwen3-TTS`, escribe números y siglas como se pronuncian (*"dos coma tres kilómetros"*, *"Boeing siete veintisiete"*) y usa solo perfiles con muestras distintas en `banco_voces.json`.
- **🛑 STOP GATE #1:** muestra guion numerado + `realidad_visual` + lista de recursos y espera aprobación expresa del usuario.
