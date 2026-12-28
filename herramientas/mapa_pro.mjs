// mapa_pro.mjs — Motor Cartográfico Pro del Estudio (MapLibre GL + Puppeteer)
//
// Resuelve de raíz los dos problemas clásicos en mapas animados:
//   1. PINES GEO-ANCLADOS EN MOVIMIENTO (0 px de desfase durante zoom/paneo/pitch):
//      En CADA fotograma se llama map.project([lng, lat]) tras jumpTo(camAt(p)), dibujando
//      pines y etiquetas sincronizados sobre el lienzo exacto y exportando <nombre>-track.json.
//   2. SILUETAS NEÓN REALES (país, departamento, región, ciudad):
//      Carga GeoJSON reales (herramientas/buscar_silueta_mapa.py) como capas nativas WebGL
//      con halo neón multicapa + oscurecimiento suave del resto del mapa (dim_exterior),
//      sobresaliendo con total claridad incluso sobre selva verde o relieve satelital.
//   3. SOPORTE NATIVO 9:16 (1080x1920) Y 16:9 (1920x1080) + RUTAS GEODÉSICAS + HOJA QA 4x1.
//
// Uso:
//   node herramientas/mapa_pro.mjs --config ruta/mapa_spec.json
//   node herramientas/mapa_pro.mjs --help

import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, "..");

if (process.argv.includes("--help") || process.argv.includes("-h")) {
  console.log(`Uso:
  node herramientas/mapa_pro.mjs --config proyectos/<p>/mapa_spec.json [--keep-frames]

Campos principales de mapa_spec.json:
  nombre         Nombre base de salida (genera <nombre>.mp4, <nombre>-track.json y <nombre>-qa.jpg)
  salida         Carpeta destino (por defecto: directorio del JSON)
  width, height  Resolución nativa (ej. 1080x1920 para Shorts 9:16 o 1920x1080 para 16:9)
  fps, duracion  Fotogramas por segundo (30) y duración total en segundos
  estilo         satellite | dark | light | URL {z}/{x}/{y}
  proyeccion     globe | mercator
  from, center   [lng, lat] inicio y destino
  zstart, zend   Zoom inicial y final (1.8 = globo, 5 = país, 8 = depto, 12 = ciudad)
  pitch, bearing Inclinación (0..60) y rotación
  pan, hold      Fracciones [0..1] donde termina el paneo y el zoom
  dim_exterior   0..0.75 oscurecimiento suave fuera de las siluetas para que resalten en neón
  siluetas       [{ archivo, nombre, color, relleno_opacidad, aparece_t, pulso }]
  pines          [{ id, nombre, subtitulo, lng, lat, color, aparece_t, mostrar_en_movimiento }]
  rutas          [{ id, desde:[lng,lat], hasta:[lng,lat], color, inicio_t, fin_t }]
`);
  process.exit(0);
}

function getArg(flag) {
  const i = process.argv.indexOf(flag);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : null;
}

const configArg = getArg("--config");
if (!configArg) {
  console.error("Falta --config <ruta/mapa_spec.json>. Usa --help para ver el formato.");
  process.exit(1);
}
const KEEP_FRAMES = process.argv.includes("--keep-frames");
const USE_GPU = process.argv.includes("--gpu") || false;
const NO_TILE_CACHE = process.argv.includes("--no-cache");
const configPath = resolve(process.cwd(), configArg);
const spec = JSON.parse(readFileSync(configPath, "utf-8"));
const TILE_CACHE_DIR = join(ROOT, ".cache", "map_tiles");
if (!NO_TILE_CACHE) mkdirSync(TILE_CACHE_DIR, { recursive: true });

function resolvePath(p) {
  if (!p) return null;
  if (isAbsolute(p)) return p;
  const fromRoot = resolve(ROOT, p);
  if (existsSync(fromRoot)) return fromRoot;
  return resolve(dirname(configPath), p);
}

function resolvePuppeteer() {
  const candidates = [
    process.env.HYPERFRAMES_PUPPETEER_CORE,
    join(ROOT, "herramientas", "hyperframes", "node_modules", "puppeteer-core"),
  ].filter(Boolean);
  for (const dir of candidates) {
    const pkg = join(dir, "package.json");
    if (existsSync(pkg)) {
      const m = JSON.parse(readFileSync(pkg, "utf-8"));
      const entry = m.exports?.["."]?.import || m.module || m.main || "lib/esm/puppeteer/puppeteer-core.js";
      return pathToFileURL(join(dir, entry)).href;
    }
  }
  throw new Error("No se encontró puppeteer-core en herramientas/hyperframes/node_modules/puppeteer-core.");
}

function resolveChrome() {
  if (process.env.CHROME && existsSync(process.env.CHROME)) return process.env.CHROME;
  const exe = process.platform === "win32" ? "chrome-headless-shell.exe" : "chrome-headless-shell";
  const base = join(homedir(), ".cache", "puppeteer", "chrome-headless-shell");
  if (existsSync(base)) {
    for (const v of readdirSync(base).sort().reverse()) {
      try {
        for (const inner of readdirSync(join(base, v))) {
          const bin = join(base, v, inner, exe);
          if (existsSync(bin)) return bin;
        }
      } catch {
        /* ignore */
      }
    }
  }
  for (const c of [
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
  ]) {
    if (existsSync(c)) return c;
  }
  throw new Error("Chrome/chrome-headless-shell no encontrado. Define CHROME o instala puppeteer browser.");
}

function resolveFfmpeg() {
  const check = spawnSync("ffmpeg", ["-version"], { stdio: "ignore" });
  if (check.status === 0) return "ffmpeg";
  const winget = join(process.env.LOCALAPPDATA || "", "Microsoft", "WinGet", "Packages");
  if (existsSync(winget)) {
    for (const d of readdirSync(winget)) {
      if (!d.toLowerCase().includes("ffmpeg")) continue;
      const stack = [join(winget, d)];
      while (stack.length) {
        const cur = stack.pop();
        for (const e of readdirSync(cur, { withFileTypes: true })) {
          const full = join(cur, e.name);
          if (e.isDirectory()) stack.push(full);
          else if (e.name.toLowerCase() === "ffmpeg.exe") return full;
        }
      }
    }
  }
  return "ffmpeg";
}

// --- Cargar y validar parámetros ---
const NAME = String(spec.nombre || "mapa_pro").replace(/[^a-zA-Z0-9_-]/g, "_");
const OUT = spec.salida ? resolve(ROOT, spec.salida) : dirname(configPath);
mkdirSync(OUT, { recursive: true });
const WIDTH = Number(spec.width || 1080);
const HEIGHT = Number(spec.height || 1920);
const FPS = Number(spec.fps || 30);
const DUR = Number(spec.duracion || 6.0);
const N = Math.max(2, Math.round(FPS * DUR));
const STYLE = String(spec.estilo || "satellite");
const PROJECTION = spec.proyeccion === "mercator" ? "mercator" : "globe";
const CENTER = spec.center || [-69.9406, -4.2153];
const FROM = spec.from || null;
const ZSTART = Number(spec.zstart ?? 3.2);
const ZEND = Number(spec.zend ?? 9.2);
const PITCH = Number(spec.pitch ?? 28);
const BEARING = Number(spec.bearing ?? 0);
const PAN = Number(spec.pan ?? 0.35);
const HOLD = Number(spec.hold ?? 0.72);
const DIM_EXTERIOR = Math.max(0, Math.min(0.75, Number(spec.dim_exterior ?? 0.32)));

const TILES =
  {
    satellite: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    dark: "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png",
    light: "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
  }[STYLE] || STYLE;

// Cargar siluetas GeoJSON desde disco
const siluetas = (spec.siluetas || []).map((s, idx) => {
  const file = resolvePath(s.archivo);
  if (!file || !existsSync(file)) {
    throw new Error(`Silueta GeoJSON no encontrada: ${s.archivo}. Descárgala primero con buscar_silueta_mapa.py`);
  }
  const gj = JSON.parse(readFileSync(file, "utf-8"));
  const firstProps = gj.features?.[0]?.properties || {};
  return {
    id: `sil_${idx}`,
    nombre: s.nombre || firstProps.nombre || `Zona ${idx + 1}`,
    color: s.color || firstProps.neon_color || "#22D3EE",
    relleno_opacidad: Number(s.relleno_opacidad ?? 0.16),
    aparece_t: Number(s.aparece_t ?? 0.0),
    pulso: s.pulso !== false,
    etiqueta_centro: s.etiqueta_centro !== false,
    centro: s.centro || firstProps.centro || null,
    geojson: gj,
  };
});

// Construir máscara mundial con agujeros para oscurecer sutilmente el exterior de las siluetas
function buildDimMask(sils) {
  if (!sils.length || DIM_EXTERIOR <= 0) return null;
  const worldRing = [
    [-179.9, -85],
    [179.9, -85],
    [179.9, 85],
    [-179.9, 85],
    [-179.9, -85],
  ];
  const holes = [];
  for (const s of sils) {
    for (const f of s.geojson.features || []) {
      const g = f.geometry;
      if (!g) continue;
      if (g.type === "Polygon" && g.coordinates?.[0]) holes.push(g.coordinates[0]);
      else if (g.type === "MultiPolygon") {
        for (const poly of g.coordinates || []) {
          if (poly?.[0]) holes.push(poly[0]);
        }
      }
    }
  }
  if (!holes.length) return null;
  return {
    type: "FeatureCollection",
    features: [{ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [worldRing, ...holes] } }],
  };
}

const dimMask = buildDimMask(siluetas);

const pines = (spec.pines || []).map((p, idx) => ({
  id: p.id || `pin_${idx}`,
  nombre: String(p.nombre || `Punto ${idx + 1}`),
  subtitulo: String(p.subtitulo || ""),
  lng: Number(p.lng),
  lat: Number(p.lat),
  color: p.color || "#F59E0B",
  aparece_t: Number(p.aparece_t ?? 0.0),
  mostrar_en_movimiento: p.mostrar_en_movimiento !== false,
}));

const rutas = (spec.rutas || []).map((r, idx) => ({
  id: r.id || `ruta_${idx}`,
  desde: r.desde,
  hasta: r.hasta,
  color: r.color || "#FB7185",
  inicio_t: Number(r.inicio_t ?? 0.5),
  fin_t: Number(r.fin_t ?? Math.max(1.5, DUR * 0.65)),
}));

// Estrellas deterministas detrás del globo
let seed = 11;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const STARS = `<svg id="stars" width="${WIDTH}" height="${HEIGHT}">${Array.from({ length: 240 }, () => {
  const x = (rnd() * WIDTH).toFixed(0);
  const y = (rnd() * HEIGHT).toFixed(0);
  const r = (rnd() * 1.4 + 0.4).toFixed(2);
  const a = (rnd() * 0.6 + 0.2).toFixed(2);
  return `<circle cx="${x}" cy="${y}" r="${r}" fill="#fff" opacity="${a}"/>`;
}).join("")}</svg>`;

const PAGE = `<!doctype html><html><head>
<meta charset="utf-8" />
<link href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.css" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.js"></script>
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  html, body { width:${WIDTH}px; height:${HEIGHT}px; overflow:hidden; background:radial-gradient(ellipse at 50% 52%, #0b1833 0%, #050914 58%, #020308 100%); font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  #stars, #map, #overlay { position:absolute; inset:0; width:${WIDTH}px; height:${HEIGHT}px; }
  #overlay { pointer-events:none; z-index:10; overflow:hidden; }
  .maplibregl-control-container { display:none!important; }
  .geo-pin { position:absolute; left:0; top:0; width:0; height:0; will-change:transform, opacity; }
  .pin-anchor { position:absolute; left:0; top:0; transform:translate(-50%, -50%); width:22px; height:22px; display:flex; align-items:center; justify-content:center; }
  .pin-ring { position:absolute; inset:-12px; border-radius:50%; border:3px solid var(--c); opacity:0.55; }
  .pin-dot { width:14px; height:14px; border-radius:50%; background:#FFFFFF; border:4px solid var(--c); box-shadow:0 0 14px var(--c); }
  .pin-stack { position:absolute; left:0; bottom:11px; transform:translateX(-50%); display:flex; flex-direction:column; align-items:center; }
  .pin-card {
    position:relative; display:inline-flex; flex-direction:column; align-items:center;
    padding:9px 18px 10px; border-radius:12px; background:rgba(7, 15, 28, 0.90);
    border:2.5px solid var(--c); color:#F8FAFC; white-space:nowrap;
    box-shadow:0 10px 26px rgba(0,0,0,0.58), 0 0 18px var(--c-glow);
  }
  .pin-name { font-size:${WIDTH < HEIGHT ? 28 : 24}px; font-weight:800; letter-spacing:0.01em; line-height:1.08; color:#FFFFFF; }
  .pin-sub { font-size:${WIDTH < HEIGHT ? 18 : 16}px; font-weight:700; color:#CBD5E1; margin-top:2px; letter-spacing:0.03em; text-transform:uppercase; }
  .pin-stem { width:3px; height:20px; background:var(--c); }
  .zone-lbl {
    position:absolute; left:0; top:0; transform:translate(-50%, -50%);
    padding:5px 14px; border-radius:999px; background:rgba(6, 13, 24, 0.78);
    border:1.8px solid var(--c); color:#FFFFFF; font-size:${WIDTH < HEIGHT ? 22 : 20}px;
    font-weight:800; letter-spacing:0.08em; text-transform:uppercase; white-space:nowrap;
    box-shadow:0 0 16px var(--c-glow);
  }
</style>
</head><body>
${PROJECTION === "globe" ? STARS : ""}
<div id="map"></div>
<div id="overlay"></div>
<script>
const WIDTH=${WIDTH}, HEIGHT=${HEIGHT}, DUR=${DUR};
const CENTER=${JSON.stringify(CENTER)}, FROM=${JSON.stringify(FROM)};
const ZSTART=${ZSTART}, ZEND=${ZEND}, PITCH=${PITCH}, BEARING=${BEARING}, PAN=${PAN}, HOLD=${HOLD};
const GLOBE=${PROJECTION === "globe"};
const DIM_EXTERIOR=${DIM_EXTERIOR};
const SILUETAS=${JSON.stringify(siluetas)};
const DIM_MASK=${JSON.stringify(dimMask)};
const PINES=${JSON.stringify(pines)};
const RUTAS=${JSON.stringify(rutas)};

function ease(x){ return x < 0.5 ? 4*x*x*x : 1 - Math.pow(-2*x+2, 3)/2; }
function sine(x){ return -(Math.cos(Math.PI*x) - 1)/2; }
function seg(p,a,b){ return b <= a ? 1 : Math.min(1, Math.max(0, (p-a)/(b-a))); }
function hexGlow(hex){
  const m = /^#?([a-f\\d]{2})([a-f\\d]{2})([a-f\\d]{2})$/i.exec(hex || "#22D3EE");
  if(!m) return "rgba(34,211,238,0.55)";
  return "rgba(" + parseInt(m[1],16) + "," + parseInt(m[2],16) + "," + parseInt(m[3],16) + ",0.55)";
}
function camAt(p){
  const s = FROM ? sine(seg(p, 0, PAN)) : 1;
  const t = ease(seg(p, FROM ? PAN/2 : 0, HOLD));
  const c = FROM ? [FROM[0] + (CENTER[0]-FROM[0])*s, FROM[1] + (CENTER[1]-FROM[1])*s] : CENTER;
  return { center: c, zoom: ZSTART + (ZEND - ZSTART)*t, pitch: PITCH*t, bearing: BEARING*t };
}
function frontHemisphere(lng, lat, camCenter){
  if(!GLOBE) return true;
  const rad = Math.PI/180;
  const a1 = lat*rad, o1 = lng*rad, a2 = camCenter[1]*rad, o2 = camCenter[0]*rad;
  const dot = Math.sin(a1)*Math.sin(a2) + Math.cos(a1)*Math.cos(a2)*Math.cos(o1 - o2);
  return dot > 0.08;
}
function routeCoords(a, b, frac){
  const steps = 64;
  const maxIdx = Math.max(1, Math.round(steps * Math.min(1, Math.max(0, frac))));
  const pts = [];
  for(let k=0; k<=maxIdx; k++){
    const u = k / steps;
    const lng = a[0] + (b[0] - a[0]) * u;
    const lat = a[1] + (b[1] - a[1]) * u + Math.sin(Math.PI * u) * Math.min(6, Math.hypot(b[0]-a[0], b[1]-a[1]) * 0.14);
    pts.push([lng, lat]);
  }
  return pts;
}

const map = new maplibregl.Map({
  container: "map",
  style: {
    version: 8,
    projection: { type: GLOBE ? "globe" : "mercator" },
    sky: GLOBE ? { "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 1, 7, 0] } : undefined,
    sources: { s: { type: "raster", tiles: [${JSON.stringify(TILES)}], tileSize: 256, maxzoom: 19 } },
    layers: (GLOBE ? [] : [{ id: "bg", type: "background", paint: { "background-color": "#050812" } }])
      .concat([{ id: "s", type: "raster", source: "s" }]),
  },
  center: FROM || CENTER,
  zoom: ZSTART,
  pitch: 0,
  bearing: 0,
  interactive: false,
  attributionControl: false,
  fadeDuration: 0,
  preserveDrawingBuffer: true,
  maxTileCacheSize: 6000,
  canvasContextAttributes: { alpha: GLOBE, preserveDrawingBuffer: true },
});

const overlay = document.getElementById("overlay");
const pinNodes = {};
const zoneNodes = {};

window.__ready = new Promise((res) => {
  map.on("load", () => {
    if (DIM_MASK) {
      map.addSource("dim_mask", { type: "geojson", data: DIM_MASK });
      map.addLayer({ id: "dim_mask_fill", type: "fill", source: "dim_mask", paint: { "fill-color": "#030712", "fill-opacity": 0 } });
    }
    for (const s of SILUETAS) {
      map.addSource(s.id, { type: "geojson", data: s.geojson });
      map.addLayer({ id: s.id + "_fill", type: "fill", source: s.id, paint: { "fill-color": s.color, "fill-opacity": 0 } });
      map.addLayer({ id: s.id + "_glow2", type: "line", source: s.id, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": s.color, "line-width": 18, "line-blur": 14, "line-opacity": 0 } });
      map.addLayer({ id: s.id + "_glow1", type: "line", source: s.id, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": s.color, "line-width": 7, "line-blur": 4, "line-opacity": 0 } });
      map.addLayer({ id: s.id + "_core", type: "line", source: s.id, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#FFFFFF", "line-width": 2.6, "line-opacity": 0 } });
      if (s.etiqueta_centro && s.centro) {
        const el = document.createElement("div");
        el.className = "zone-lbl";
        el.style.setProperty("--c", s.color);
        el.style.setProperty("--c-glow", hexGlow(s.color));
        el.textContent = s.nombre;
        el.style.opacity = "0";
        overlay.appendChild(el);
        zoneNodes[s.id] = el;
      }
    }
    for (const r of RUTAS) {
      map.addSource(r.id, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({ id: r.id + "_glow", type: "line", source: r.id, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": r.color, "line-width": 14, "line-blur": 10, "line-opacity": 0.45 } });
      map.addLayer({ id: r.id + "_core", type: "line", source: r.id, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#FFFFFF", "line-width": 3.5, "line-opacity": 0.95 } });
    }
    for (const p of PINES) {
      const el = document.createElement("div");
      el.className = "geo-pin";
      el.style.setProperty("--c", p.color);
      el.style.setProperty("--c-glow", hexGlow(p.color));
      el.innerHTML =
        '<div class="pin-stack"><div class="pin-card"><div class="pin-name"></div>' +
        (p.subtitulo ? '<div class="pin-sub"></div>' : '') +
        '</div><div class="pin-stem"></div></div>' +
        '<div class="pin-anchor"><div class="pin-ring"></div><div class="pin-dot"></div></div>';
      el.querySelector(".pin-name").textContent = p.nombre;
      if (p.subtitulo) el.querySelector(".pin-sub").textContent = p.subtitulo;
      el.style.opacity = "0";
      overlay.appendChild(el);
      pinNodes[p.id] = el;
    }
    res();
  });
});

window.__setFrame = function(p, tSec) {
  const cam = camAt(p);
  map.jumpTo(cam);

  // Actualizar opacidad y pulso de siluetas neón
  let maxSilOp = 0;
  for (const s of SILUETAS) {
    const fade = seg(tSec, s.aparece_t, s.aparece_t + 0.45);
    const pulse = s.pulso ? (0.86 + 0.14 * Math.sin(tSec * 4.2)) : 1.0;
    if (fade > maxSilOp) maxSilOp = fade;
    map.setPaintProperty(s.id + "_fill", "fill-opacity", s.relleno_opacidad * fade);
    map.setPaintProperty(s.id + "_glow2", "line-opacity", 0.42 * fade * pulse);
    map.setPaintProperty(s.id + "_glow1", "line-opacity", 0.85 * fade * pulse);
    map.setPaintProperty(s.id + "_core", "line-opacity", 0.96 * fade);

    const zEl = zoneNodes[s.id];
    if (zEl && s.centro) {
      const vis = frontHemisphere(s.centro[0], s.centro[1], cam.center);
      const pt = map.project(s.centro);
      const inView = vis && pt.x > -120 && pt.x < WIDTH + 120 && pt.y > -80 && pt.y < HEIGHT + 80;
      zEl.style.left = pt.x.toFixed(1) + "px";
      zEl.style.top = pt.y.toFixed(1) + "px";
      zEl.style.opacity = inView ? (fade * 0.92).toFixed(3) : "0";
    }
  }
  if (DIM_MASK) {
    map.setPaintProperty("dim_mask_fill", "fill-opacity", DIM_EXTERIOR * maxSilOp);
  }

  // Actualizar rutas geodésicas progresivas
  for (const r of RUTAS) {
    const frac = ease(seg(tSec, r.inicio_t, r.fin_t));
    const src = map.getSource(r.id);
    if (!src) continue;
    if (frac <= 0.01) {
      src.setData({ type: "FeatureCollection", features: [] });
    } else {
      src.setData({
        type: "FeatureCollection",
        features: [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: routeCoords(r.desde, r.hasta, frac) } }],
      });
    }
  }

  // Proyectar CADA PIN en coordenadas de pantalla exactas de ESTE fotograma
  const pinTrack = {};
  for (const pin of PINES) {
    const el = pinNodes[pin.id];
    const allowed = pin.mostrar_en_movimiento ? (tSec >= pin.aparece_t) : (p >= HOLD && tSec >= pin.aparece_t);
    const fade = allowed ? seg(tSec, pin.aparece_t, pin.aparece_t + 0.30) : 0;
    const vis = frontHemisphere(pin.lng, pin.lat, cam.center);
    const pt = map.project([pin.lng, pin.lat]);
    const inView = vis && pt.x > -80 && pt.x < WIDTH + 80 && pt.y > -80 && pt.y < HEIGHT + 80;
    const show = inView && fade > 0.01;
    el.style.left = pt.x.toFixed(1) + "px";
    el.style.top = pt.y.toFixed(1) + "px";
    const scale = 0.78 + 0.22 * fade;
    el.style.transform = "scale(" + scale.toFixed(3) + ")";
    el.style.opacity = show ? fade.toFixed(3) : "0";
    const ring = el.querySelector(".pin-ring");
    if (ring) {
      const pulse = 1 + 0.38 * ((tSec * 1.4) % 1);
      ring.style.transform = "scale(" + pulse.toFixed(3) + ")";
      ring.style.opacity = (0.75 * (1 - ((tSec * 1.4) % 1))).toFixed(3);
    }
    pinTrack[pin.id] = { x: +pt.x.toFixed(2), y: +pt.y.toFixed(2), visible: show };
  }

  return { cam, pines: pinTrack };
};

window.__waitIdle = function(ms) {
  return new Promise((res) => {
    const t0 = performance.now();
    (function poll() {
      if (map.loaded() && map.areTilesLoaded()) {
        map.triggerRepaint();
        requestAnimationFrame(() => requestAnimationFrame(() => res(false)));
        return;
      }
      if (performance.now() - t0 > (ms || 9000)) {
        res(!map.areTilesLoaded());
        return;
      }
      setTimeout(poll, 40);
    })();
  });
};
</script></body></html>`;

const puppeteer = await import(resolvePuppeteer());
const chromeBin = resolveChrome();
const ffmpegBin = resolveFfmpeg();
const framesDir = join(OUT, `frames_${NAME}`);
mkdirSync(framesDir, { recursive: true });

const wantGpu = USE_GPU || Boolean(spec.gpu);
const gpuArgs = [
  "--no-sandbox",
  "--hide-scrollbars",
  "--use-gl=angle",
  process.platform === "win32" ? "--use-angle=d3d11" : "--use-angle=gl",
  "--enable-gpu",
  "--ignore-gpu-blocklist",
  "--force_high_performance_gpu",
  "--enable-webgl",
  `--window-size=${WIDTH},${HEIGHT}`,
];
const cpuArgs = [
  "--no-sandbox",
  "--hide-scrollbars",
  "--use-gl=angle",
  "--use-angle=swiftshader",
  "--enable-unsafe-swiftshader",
  "--enable-webgl",
  `--window-size=${WIDTH},${HEIGHT}`,
];

let browser;
try {
  browser = await puppeteer.launch({
    executablePath: chromeBin,
    headless: true,
    args: wantGpu ? gpuArgs : cpuArgs,
  });
} catch (err) {
  if (!wantGpu) throw err;
  console.warn("[mapa_pro] WebGL GPU falló al iniciar; usando fallback SwiftShader CPU...");
  browser = await puppeteer.launch({
    executablePath: chromeBin,
    headless: true,
    args: cpuArgs,
  });
}

const track = {
  nombre: NAME,
  width: WIDTH,
  height: HEIGHT,
  fps: FPS,
  duracion: DUR,
  proyeccion: PROJECTION,
  siluetas: siluetas.map((s) => ({ id: s.id, nombre: s.nombre, color: s.color })),
  pines: pines.map((p) => ({ id: p.id, nombre: p.nombre, lng: p.lng, lat: p.lat, color: p.color })),
  frames: [],
};

try {
  const page = await browser.newPage();
  await page.setViewport({ width: WIDTH, height: HEIGHT, deviceScaleFactor: 1 });
  let cacheHits = 0;
  let cacheMisses = 0;
  if (!NO_TILE_CACHE) {
    await page.setRequestInterception(true);
    page.on("request", async (req) => {
      const url = req.url();
      const esTile =
        req.resourceType() === "image" &&
        (url.includes("/tile/") || url.includes("basemaps.cartocdn.com") || url.includes("arcgisonline.com"));
      if (!esTile) {
        req.continue();
        return;
      }
      const key = createHash("sha1").update(url).digest("hex");
      const file = join(TILE_CACHE_DIR, `${key}.bin`);
      if (existsSync(file)) {
        cacheHits++;
        const ct = url.toLowerCase().endsWith(".png") ? "image/png" : "image/jpeg";
        req.respond({ status: 200, contentType: ct, body: readFileSync(file) });
        return;
      }
      cacheMisses++;
      req.continue();
    });
    page.on("response", async (resp) => {
      try {
        const url = resp.url();
        if (
          resp.status() === 200 &&
          (url.includes("/tile/") || url.includes("basemaps.cartocdn.com") || url.includes("arcgisonline.com"))
        ) {
          const key = createHash("sha1").update(url).digest("hex");
          const file = join(TILE_CACHE_DIR, `${key}.bin`);
          if (!existsSync(file)) {
            const buf = await resp.buffer();
            if (buf && buf.length > 256) writeFileSync(file, buf);
          }
        }
      } catch {
        /* ignore cache write error */
      }
    });
  }
  await page.setContent(PAGE, { waitUntil: "load" });
  await page.evaluate(() => window.__ready);
  console.log(
    `[mapa_pro] ${NAME} (${WIDTH}x${HEIGHT} @ ${FPS}fps, ${N} cuadros) | siluetas=${siluetas.length} | pines=${pines.length} | rutas=${rutas.length}`
  );
  const t0 = Date.now();
  const timeouts = [];
  for (let i = 0; i < N; i++) {
    const p = N === 1 ? 1 : i / (N - 1);
    const tSec = i / FPS;
    const frameMeta = await page.evaluate((pp, tt) => window.__setFrame(pp, tt), p, tSec);
    const timedOut = await page.evaluate((ms) => window.__waitIdle(ms), 9000);
    if (timedOut) timeouts.push(i);
    const shot = await page.screenshot({ clip: { x: 0, y: 0, width: WIDTH, height: HEIGHT }, optimizeForSpeed: true });
    writeFileSync(join(framesDir, `f${String(i).padStart(4, "0")}.png`), shot);
    track.frames.push({ frame: i, t: +tSec.toFixed(3), ...frameMeta });
    if (i % 30 === 0 || i === N - 1) {
      const per = (Date.now() - t0) / 1000 / (i + 1);
      console.log(`  [${NAME}] ${i + 1}/${N} · ${per.toFixed(2)} s/cuadro`);
    }
  }

  const mp4 = join(OUT, `${NAME}.mp4`);
  const enc = spawnSync(
    ffmpegBin,
    [
      "-y",
      "-framerate",
      String(FPS),
      "-i",
      join(framesDir, "f%04d.png"),
      "-c:v",
      "libx264",
      "-pix_fmt",
      "yuv420p",
      "-g",
      "15",
      "-bf",
      "0",
      "-crf",
      "16",
      "-movflags",
      "+faststart",
      mp4,
    ],
    { stdio: "pipe" }
  );
  if (enc.status !== 0) {
    throw new Error(`FFmpeg falló al codificar ${mp4}: ${enc.stderr?.toString("utf-8")}`);
  }

  // Hoja QA automática 4x1 (inicio, zoom 35%, acercamiento 70%, destino 100%)
  const qaIdx = [0, Math.floor((N - 1) * 0.35), Math.floor((N - 1) * 0.7), N - 1];
  const qaPath = join(OUT, `${NAME}-qa.jpg`);
  const qaArgs = ["-y"];
  for (const idx of qaIdx) qaArgs.push("-i", join(framesDir, `f${String(idx).padStart(4, "0")}.png`));
  qaArgs.push(
    "-filter_complex",
    "[0:v][1:v][2:v][3:v]hstack=inputs=4,scale=1920:-1",
    "-q:v",
    "3",
    qaPath
  );
  spawnSync(ffmpegBin, qaArgs, { stdio: "ignore" });

  const trackPath = join(OUT, `${NAME}-track.json`);
  writeFileSync(trackPath, JSON.stringify(track), "utf-8");

  if (!KEEP_FRAMES) {
    rmSync(framesDir, { recursive: true, force: true });
  }
  console.log(`[mapa_pro] OK -> ${mp4}`);
  if (!NO_TILE_CACHE) {
    console.log(`[mapa_pro] Caché de tiles: ${cacheHits} hits / ${cacheMisses} descargas nuevas`);
  }
  console.log(`[mapa_pro] Track cuadro a cuadro -> ${trackPath}`);
  console.log(`[mapa_pro] Hoja QA (4 momentos del zoom) -> ${qaPath}`);
  if (timeouts.length) {
    console.warn(`[mapa_pro] AVISO: ${timeouts.length}/${N} cuadros agotaron timeout de tiles.`);
  }
} finally {
  await browser.close();
}
