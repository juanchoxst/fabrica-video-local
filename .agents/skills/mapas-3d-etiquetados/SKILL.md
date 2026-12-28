---
name: mapas-3d-etiquetados
description: >-
  Pipeline profesional de Cartografía con Mapas Reales Animados para HyperFrames:
  (1) Motor Pro del Estudio (`herramientas/mapa_pro.mjs` + `herramientas/buscar_silueta_mapa.py`
  sobre MapLibre GL + GeoJSON reales) con siluetas neón verificadas de países, departamentos,
  regiones o ciudades y pines geo-anclados cuadro a cuadro sin desfase durante zoom/movimiento; y
  (2) Relieve 3D PBR en Blender 5.3 directo a MP4 con proyección `world_to_camera_view`.
---

# Cartografía con Mapas Reales Animados (Siluetas Neón + Pines Geo-Anclados)

El estudio cuenta con **2 motores reales de cartografía** que se integran directamente en **HyperFrames** sin adivinar coordenadas ni mostrar mapas verdes vacíos donde no se distingue qué zona se está señalando.

---

## Reglas Innegociables de Precisión Cartográfica (OBLIGATORIAS)

1. **PROHIBIDO colocar pines o etiquetas geográficas «a ojo» en HTML estático sobre un mapa en movimiento (`zoom` / `flyTo` / `pan`):**
   - Si la cámara se mueve, un pin HTML fijo cae sobre el mar o una ciudad equivocada.
   - Todo pin sobre mapa debe ir **proyectado matemáticamente en CADA fotograma** desde sus coordenadas verificadas `(lng, lat)` mediante `herramientas/mapa_pro.mjs` (`map.project()` cuadro a cuadro + `<nombre>-track.json`) o `world_to_camera_view()` en Blender 3D.
2. **Silueta Neón Real obligatoria al mencionar un país, departamento, estado, región o ciudad:**
   - **PROHIBIDO** mostrar solo un fondo satelital verde/café genérico sin marcar el contorno geográfico real.
   - Descarga y cachea primero el polígono administrativo real con `herramientas/buscar_silueta_mapa.py` (OpenStreetMap/Nominatim → `recursos/mapas/siluetas/<slug>.geojson`) y resáltalo en `mapa_pro.mjs` con borde neón multicapa (`color`, `relleno_opacidad: 0.14–0.20`) + oscurecimiento suave exterior (`dim_exterior: 0.30–0.42`) para que la zona se identifique en menos de 1 segundo.
3. **Coordenadas siempre verificadas (0 inventos):**
   - Resuelve cada punto con `python herramientas/buscar_silueta_mapa.py --punto "<Lugar exacto>"` y guarda el dato en `hechos.json`.
4. **Verificación visual obligatoria en movimiento (`<nombre>-qa.jpg`):**
   - `mapa_pro.mjs` genera automáticamente `<nombre>-qa.jpg` (tira 4×1 al `0 %`, `35 %`, `70 %` y `100 %` del zoom). Revísala con `read_file` para confirmar que la silueta neón y el pin permanecen clavados en el punto exacto durante todo el movimiento antes de montar en HyperFrames.
5. **Cero saturación y cero Foley incongruente:**
   - Máximo `1–3` pines/etiquetas por plano (`≥ 28 px` en `9:16`), sin repetir en pastillas lo que ya dice el subtítulo.
   - Sobre mapas aéreos usa *whoosh* sutil o pulso documental limpio; **PROHIBIDO** pasos o multitudes sobre mapas.

---

## Motor A (PREFERIDO): `buscar_silueta_mapa.py` + `mapa_pro.mjs` (MapLibre GL + Siluetas Neón + Pines Geo-Anclados)

### Paso 1 — Descargar siluetas GeoJSON y coordenadas verificadas (con caché local)
```powershell
# País, departamento, estado, región o ciudad (cacheado en recursos/mapas/siluetas/)
python .\herramientas\buscar_silueta_mapa.py --buscar "Cusco, Peru" --tipo departamento --color "#22D3EE"
python .\herramientas\buscar_silueta_mapa.py --buscar "Peru" --tipo pais --color "#F59E0B"
python .\herramientas\buscar_silueta_mapa.py --buscar "Cusco, Peru" --tipo ciudad --color "#FB7185"

# Coordenada exacta para pin (sin adivinar)
python .\herramientas\buscar_silueta_mapa.py --punto "Cusco, Peru"
```
*(Requiere red solo la primera vez que se consulta un lugar; luego corre 100 % desde caché local).*

### Paso 2 — Crear `mapa_spec.json` y renderizar MP4 all-intra + track cuadro a cuadro + hoja QA
```json
{
  "nombre": "zoom_andes_cusco",
  "salida": "proyectos/<proyecto>/hf_video/assets/clips_3d",
  "width": 1080,
  "height": 1920,
  "fps": 30,
  "duracion": 5.5,
  "estilo": "satellite",
  "proyeccion": "globe",
  "from": [-77.0428, -12.0464],
  "center": [-71.9675, -13.5319],
  "zstart": 3.8,
  "zend": 8.6,
  "pitch": 30,
  "bearing": -10,
  "pan": 0.35,
  "hold": 0.78,
  "dim_exterior": 0.36,
  "siluetas": [
    {
      "archivo": "recursos/mapas/siluetas/cusco_peru.geojson",
      "nombre": "Cusco",
      "color": "#22D3EE",
      "relleno_opacidad": 0.16,
      "aparece_t": 0.3,
      "pulso": true
    }
  ],
  "pines": [
    {
      "id": "cusco",
      "nombre": "Cusco",
      "subtitulo": "Andes · Perú",
      "lng": -71.9675,
      "lat": -13.5319,
      "color": "#F59E0B",
      "aparece_t": 0.8,
      "mostrar_en_movimiento": true
    }
  ],
  "rutas": [
    {
      "id": "lim_cuz",
      "desde": [-77.0428, -12.0464],
      "hasta": [-71.9675, -13.5319],
      "color": "#FB7185",
      "inicio_t": 0.6,
      "fin_t": 3.4
    }
  ]
}
```

```powershell
# Ejecutar fuera del sandbox (headless Chrome + tiles satelitales)
node .\herramientas\mapa_pro.mjs --config ".\proyectos\<proyecto>\mapa_spec.json"
```

Salidas generadas automáticamente:
- `<nombre>.mp4`: vídeo `all-intra (-g 1)` a `30 fps` en resolución nativa (`1080×1920` o `1920×1080`) listo para HyperFrames.
- `<nombre>-track.json`: posición `(x, y, visible)` exacta de cada pin en cada fotograma (`0..N-1`) por si deseas acoplar animaciones extra en HyperFrames.
- `<nombre>-qa.jpg`: tira 4×1 (`0 %`, `35 %`, `70 %`, `100 %`) para auditar con `read_file` antes de seguir.

---

## Motor B (Relieve Topográfico 3D PBR): Blender 5.3

Úsalo cuando el guion necesite **relieve 3D dramático exagerado** (montañas, cordilleras, inundaciones, ríos en 3D con iluminación solar física):
1. Usa `recursos/mapas/natural_earth/`, heightmaps reales (DEM) y las siluetas de `recursos/mapas/siluetas/` dentro de Blender 5.3.
2. Renderiza el mapa 3D en **Blender 5.3** directo a `.mp4` usando `herramientas/blender_mp4_helper.py` (`configurar_eevee_mp4` o `configurar_cycles_optix_mp4`).
3. Proyecta las coordenadas exactas 3D → 2D **en cada fotograma** con `bpy_extras.object_utils.world_to_camera_view(scene, cam, Vector((x, y, z)))` a `escena_<i>_labels.json` y ancla los pines/etiquetas en **HyperFrames** sin desfase.
