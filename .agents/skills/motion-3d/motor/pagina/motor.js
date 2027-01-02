// motor.js · el motor de motion-3d (versión 2: «calidad de estudio»).
//
// Pone todo lo que no cambia de un vídeo a otro (renderer, luz, postproceso,
// tipografía, cámara por claves, rótulos…) y carga la ESCENA que escribe Claude:
//
//   export const ajustes = { duracion: 15, formato: '16:9', post: { ... } };
//   export function crear(THREE, ctx) {
//     ...monta objetos, luces y cámara...
//     return { pintar(t) { ...coloca todo para el segundo t... } };
//   }
//
// Regla de oro: pintar(t) depende SOLO de t. Nada de requestAnimationFrame,
// Date.now ni Math.random dentro de pintar: así cada fotograma sale idéntico
// por mucho que se repita, se puede dibujar en cualquier orden y el desenfoque
// de movimiento (varios instantes por fotograma) funciona solo.
//
// Tubería de imagen por fotograma (GPU):
//   N subfotogramas (escena → HDR con MSAA) promediados = desenfoque de movimiento
//   → oclusión ambiental (GTAO) → profundidad de campo con bokeh (+ efecto maqueta)
//   → resplandor (bloom) → tone mapping (ACES / AgX / neutro) → gradación de color,
//   aberración cromática, viñeta y grano → capa 2D (rótulos y títulos nítidos).
// En CPU (SwiftShader) se rebaja sola: sin GTAO, sin subfotogramas, bokeh con menos muestras.

import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { TTFLoader } from 'three/addons/loaders/TTFLoader.js';
import { Font } from 'three/addons/loaders/FontLoader.js';
import { TextGeometry } from 'three/addons/geometries/TextGeometry.js';
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { Reflector } from 'three/addons/objects/Reflector.js';
import { RectAreaLightUniformsLib } from 'three/addons/lights/RectAreaLightUniformsLib.js';
import * as BufferGeometryUtils from 'three/addons/utils/BufferGeometryUtils.js';

const FORMATOS = { '16:9': [1920, 1080], '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350] };

let W = 1920, H = 1080, FPS = 30;
let renderer, escena, camara, comp, g;
let pintarEscena = () => {}, dibujar2d = null, debajo2d = null;
let rotulos = [], titulos = [], cifras = [], banners = [], contactos = [], tras = [];
let fuente3d = null;
let Q = null;            // calidad efectiva (gpu/cpu, boceto/final)
let P = null;            // ajustes de postproceso vivos (la escena los cambia)
let camInfo = { mira: null, foco: null, apertura: null };

// ---------------------------------------------------------------------------
//  Curvas de movimiento (ease) y utilidades de tiempo
// ---------------------------------------------------------------------------
const c1 = 1.70158, c2 = c1 * 1.525, c3 = c1 + 1;
const ease = {
  lineal: x => x,
  suave: x => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
  salida: x => 1 - Math.pow(1 - x, 3),
  entrada: x => x * x * x,
  salidaFuerte: x => 1 - Math.pow(1 - x, 5),
  suaveFuerte: x => (x < 0.5 ? 16 * x ** 5 : 1 - Math.pow(-2 * x + 2, 5) / 2),
  expo: x => (x === 1 ? 1 : 1 - Math.pow(2, -10 * x)),
  rebote: x => 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2),
  // anticipación: retrocede un poco antes de salir (cosas que «cogen impulso»)
  anticipa: x => c3 * x * x * x - c1 * x * x,
  anticipaRebote: x => (x < 0.5 ? (Math.pow(2 * x, 2) * ((c2 + 1) * 2 * x - c2)) / 2 : (Math.pow(2 * x - 2, 2) * ((c2 + 1) * (x * 2 - 2) + c2) + 2) / 2),
  elastico: x => (x === 0 || x === 1) ? x : Math.pow(2, -10 * x) * Math.sin((x * 10 - 0.75) * (2 * Math.PI) / 3) + 1,
  botar: x => {
    const n1 = 7.5625, d1 = 2.75;
    if (x < 1 / d1) return n1 * x * x;
    if (x < 2 / d1) return n1 * (x -= 1.5 / d1) * x + 0.75;
    if (x < 2.5 / d1) return n1 * (x -= 2.25 / d1) * x + 0.9375;
    return n1 * (x -= 2.625 / d1) * x + 0.984375;
  },
};
const curva = e => (typeof e === 'function' ? e : (ease[e] || ease.lineal));
const limitar = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const entre = (t, a, b, e = 'lineal') => curva(e)(limitar((t - a) / (b - a || 1e-6)));
const mezcla = (a, b, p) => {
  if (Array.isArray(a)) return a.map((v, i) => v + (b[i] - v) * p);
  if (a && a.isColor) return a.clone().lerp(b, p);
  if (a && a.isVector3) return a.clone().lerp(b, p);
  return a + (b - a) * p;
};
// muelle(t, inicio, {frecuencia, amortigua}) → 0→1 con sobrepaso y oscilación que se apaga
function muelle(t, inicio, op = {}) {
  const s = t - inicio;
  if (s <= 0) return 0;
  const f = op.frecuencia ?? 2.2, a = op.amortigua ?? 6;
  return 1 - Math.exp(-a * s) * Math.cos(2 * Math.PI * f * s);
}

function claves(t, pares, e = 'suave') {
  if (t <= pares[0][0]) return pares[0][1];
  for (let i = 0; i < pares.length - 1; i++) {
    const [t0, v0] = pares[i], [t1, v1, e1] = pares[i + 1];
    if (t < t1) return mezcla(v0, v1, curva(e1 || e)((t - t0) / (t1 - t0 || 1e-6)));
  }
  return pares[pares.length - 1][1];
}

function azar(semilla = 1) {
  let a = semilla >>> 0;
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let r = Math.imul(a ^ (a >>> 15), 1 | a);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

const vec = v => (v && v.isVector3 ? v.clone() : new THREE.Vector3(...(v || [0, 0, 0])));
const color = c => (c && c.isColor ? c : new THREE.Color(c));
const hdr = (c, k = 1) => color(c).clone().multiplyScalar(k);

// ---------------------------------------------------------------------------
//  Cámara
// ---------------------------------------------------------------------------
function fovAdaptado(fov) {
  if (W >= H) return fov;
  const hfov = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(fov) / 2) * 16 / 9);
  const quiero = hfov * 0.72;
  const v = 2 * Math.atan(Math.tan(quiero / 2) / (W / H));
  return Math.min(100, THREE.MathUtils.radToDeg(v));
}

// camaraPorClaves([{t, pos, mira, fov, giro, foco, apertura, ease}, ...], {continuo, deriva, ease})
//   foco: punto [x,y,z] o distancia en metros donde está nítido (por defecto, el punto «mira»)
//   apertura: cuánto se desenfoca lo que no está a foco (0 = nada, 0.3 suave, 0.8 macro)
function camaraPorClaves(lista, op = {}) {
  const ks = lista.map(k => ({ ...k, pos: vec(k.pos), mira: vec(k.mira || [0, 0, 0]), fov: k.fov ?? 35 }));
  const curvaPos = ks.length > 2 ? new THREE.CatmullRomCurve3(ks.map(k => k.pos), false, 'centripetal') : null;
  const curvaMira = ks.length > 2 ? new THREE.CatmullRomCurve3(ks.map(k => k.mira), false, 'centripetal') : null;
  const deriva = op.deriva ?? 0;
  const valFoco = k => (k.foco === undefined ? k.mira : (Array.isArray(k.foco) || k.foco.isVector3 ? vec(k.foco) : k.foco));
  return t => {
    let pos, mira, fov, giro = 0, ia = 0, ib = 0, pl = 0;
    if (t <= ks[0].t) { pos = ks[0].pos.clone(); mira = ks[0].mira.clone(); fov = ks[0].fov; giro = ks[0].giro || 0; }
    else if (t >= ks[ks.length - 1].t) { const k = ks[ks.length - 1]; ia = ib = ks.length - 1; pos = k.pos.clone(); mira = k.mira.clone(); fov = k.fov; giro = k.giro || 0; }
    else {
      let i = 0;
      while (i < ks.length - 2 && t >= ks[i + 1].t) i++;
      const a = ks[i], b = ks[i + 1];
      const local = (t - a.t) / (b.t - a.t);
      const p = curva(b.ease || op.ease || 'suave')(local);
      ia = i; ib = i + 1; pl = p;
      if (op.continuo && curvaPos) {
        const tot = ks[ks.length - 1].t - ks[0].t;
        const u = curva(op.ease || 'lineal')((t - ks[0].t) / tot);
        const tt = ks[0].t + u * tot;
        let j = 0;
        while (j < ks.length - 2 && tt >= ks[j + 1].t) j++;
        const lj = (tt - ks[j].t) / (ks[j + 1].t - ks[j].t);
        const uc = (j + lj) / (ks.length - 1);
        pos = curvaPos.getPoint(uc); mira = curvaMira.getPoint(uc);
        fov = mezcla(ks[j].fov, ks[j + 1].fov, lj);
        giro = mezcla(ks[j].giro || 0, ks[j + 1].giro || 0, lj);
        ia = j; ib = j + 1; pl = lj;
      } else {
        pos = a.pos.clone().lerp(b.pos, p); mira = a.mira.clone().lerp(b.mira, p);
        fov = mezcla(a.fov, b.fov, p); giro = mezcla(a.giro || 0, b.giro || 0, p);
      }
    }
    if (deriva) {
      pos.x += deriva * Math.sin(t * 0.61 + 0.3);
      pos.y += deriva * 0.6 * Math.sin(t * 0.83 + 1.1);
      pos.z += deriva * 0.5 * Math.sin(t * 0.47 + 2.0);
    }
    camara.position.copy(pos);
    camara.up.set(0, 1, 0);
    camara.lookAt(mira);
    if (giro) camara.rotateZ(THREE.MathUtils.degToRad(giro));
    camara.fov = fovAdaptado(fov);
    camara.updateProjectionMatrix();
    camara.updateMatrixWorld();
    // foco y apertura (profundidad de campo) siguen a las claves
    const fa = valFoco(ks[ia]), fb = valFoco(ks[ib]);
    if (typeof fa === 'number' && typeof fb === 'number') camInfo.foco = mezcla(fa, fb, pl);
    else camInfo.foco = (fa.isVector3 ? fa : mira).clone().lerp(fb.isVector3 ? fb : mira, pl);
    const aa = ks[ia].apertura, ab = ks[ib].apertura;
    camInfo.apertura = (aa === undefined && ab === undefined) ? null : mezcla(aa ?? ab, ab ?? aa, pl);
    camInfo.mira = mira;
  };
}

// Rigs de cámara ya hechos (devuelven una función cam(t) como camaraPorClaves)
const rig = {
  // órbita alrededor de un punto: ángulos en grados (0 = de frente, +z)
  orbita(op = {}) {
    const c = vec(op.centro || [0, 1, 0]), r0 = op.radio ?? 6, r1 = op.radioFin ?? r0;
    const [a0, a1] = op.angulos || [-25, 25], [h0, h1] = op.alturas || [op.alto ?? 1.5, op.alto ?? 1.5];
    const [t0, t1] = op.t || [0, 8], [f0, f1] = op.fovs || [op.fov ?? 32, op.fov ?? 32];
    return t => {
      const p = entre(t, t0, t1, op.ease || 'suave');
      const a = THREE.MathUtils.degToRad(mezcla(a0, a1, p)), r = mezcla(r0, r1, p);
      camara.position.set(c.x + Math.sin(a) * r, c.y + mezcla(h0, h1, p), c.z + Math.cos(a) * r);
      camara.up.set(0, 1, 0); camara.lookAt(c);
      camara.fov = fovAdaptado(mezcla(f0, f1, p)); camara.updateProjectionMatrix(); camara.updateMatrixWorld();
      camInfo.mira = c; camInfo.foco = op.foco ? vec(op.foco) : c; camInfo.apertura = op.apertura ?? null;
    };
  },
  // empujón (dolly in): de «desde» a «hasta» mirando a «mira»; con fov que se cierra
  empujon(op = {}) {
    return camaraPorClaves([
      { t: (op.t || [0, 8])[0], pos: op.desde, mira: op.mira, fov: (op.fovs || [34, 30])[0], apertura: op.apertura },
      { t: (op.t || [0, 8])[1], pos: op.hasta, mira: op.mira, fov: (op.fovs || [34, 30])[1], apertura: op.apertura, ease: op.ease || 'suave' },
    ], { deriva: op.deriva ?? 0.04 });
  },
  // grúa: sube o baja mientras mira al centro
  grua(op = {}) {
    const c = op.mira || [0, 1, 0];
    return camaraPorClaves([
      { t: (op.t || [0, 8])[0], pos: op.desde, mira: c, fov: op.fov ?? 32, apertura: op.apertura },
      { t: (op.t || [0, 8])[1], pos: op.hasta, mira: op.miraFin || c, fov: op.fovFin ?? op.fov ?? 32, apertura: op.apertura, ease: op.ease || 'suave' },
    ], { deriva: op.deriva ?? 0.05 });
  },
};

// ---------------------------------------------------------------------------
//  Entradas de objetos
// ---------------------------------------------------------------------------
function base(obj) {
  if (!obj.userData._base) obj.userData._base = { pos: obj.position.clone(), esc: obj.scale.clone(), rot: obj.rotation.clone() };
  return obj.userData._base;
}

function entrada(obj, t, inicio, op = {}) {
  const b = base(obj);
  const dur = op.dur ?? 0.6, dist = op.dist ?? 1, desde = op.desde || 'escala';
  let p = limitar((t - inicio) / dur);
  if (op.fin !== undefined) p = Math.min(p, 1 - limitar((t - op.fin) / (op.durSalida ?? 0.4)));
  obj.position.copy(b.pos); obj.scale.copy(b.esc); obj.rotation.copy(b.rot);
  obj.visible = p > 0.001;
  if (!obj.visible) return 0;
  if (desde === 'escala') {
    obj.scale.multiplyScalar(Math.max(0.0001, ease.rebote(p)));
  } else if (desde === 'abajo' || desde === 'arriba' || desde === 'izquierda' || desde === 'derecha') {
    const e = desde === 'arriba' ? ease.botar(p) : ease.rebote(p);
    const eje = (desde === 'abajo' || desde === 'arriba') ? 'y' : 'x';
    const signo = (desde === 'abajo' || desde === 'izquierda') ? -1 : 1;
    obj.position[eje] += signo * dist * (1 - e);
    if (desde !== 'arriba') obj.scale.multiplyScalar(Math.max(0.0001, 0.4 + 0.6 * ease.salida(p)));
  } else if (desde === 'giro') {
    obj.scale.multiplyScalar(Math.max(0.0001, ease.rebote(p)));
    obj.rotation.y += (1 - ease.salida(p)) * Math.PI * 1.5;
  } else if (desde === 'muelle') {
    const m = muelle(t, inicio, { frecuencia: op.frecuencia ?? 1.6, amortigua: op.amortigua ?? 5.5 });
    obj.scale.multiplyScalar(Math.max(0.0001, m));
  }
  return p;
}

function caida(t, inicio, op = {}) {
  const h = op.altura ?? 3, e = op.rebote ?? 0.45, gr = op.g ?? 30;
  let s = t - inicio;
  if (s <= 0) return { y: h, aplastar: 0, tocando: false };
  const t1 = Math.sqrt(2 * h / gr);
  if (s < t1) return { y: h - 0.5 * gr * s * s, aplastar: 0, tocando: false };
  s -= t1;
  let v = gr * t1 * e;
  for (let k = 0; k < 8 && v > 0.2; k++) {
    const vuelo = 2 * v / gr;
    if (s < vuelo) {
      const y = v * s - 0.5 * gr * s * s;
      const golpe = Math.max(0, 1 - s / 0.08) * (v / (gr * t1));
      return { y, aplastar: golpe, tocando: s < 0.03 };
    }
    s -= vuelo; v *= e;
  }
  return { y: 0, aplastar: 0, tocando: true };
}

// ---------------------------------------------------------------------------
//  Materiales base
// ---------------------------------------------------------------------------
const mat = {
  plastico: (c = '#e8e8e8', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.38, clearcoat: 0.35, clearcoatRoughness: 0.4, ...x }),
  brillante: (c = '#e8e8e8', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.18, clearcoat: 1, clearcoatRoughness: 0.08, ...x }),
  metal: (c = '#c9ccd1', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), metalness: 1, roughness: 0.28, ...x }),
  cepillado: (c = '#c3c6cc', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), metalness: 1, roughness: 0.42, anisotropy: 0.85, ...x }),
  ceramica: (c = '#f4f1ea', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.32, clearcoat: 0.9, clearcoatRoughness: 0.12, ...x }),
  vidrio: (c = '#dfefff', x = {}) => (Q && Q.gpu && x.transmision !== false)
    ? new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.03, metalness: 0, transmission: 1, thickness: 0.4, ior: 1.45, envMapIntensity: 1.4, clearcoat: 1, specularIntensity: 1, ...x, transmision: undefined })
    : new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.04, metalness: 0, transparent: true, opacity: 0.28, depthWrite: false, envMapIntensity: 1.6, clearcoat: 1, ...x, transmision: undefined }),
  hielo: (c = '#eaf6ff', x = {}) => (Q && Q.gpu)
    ? new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.12, transmission: 1, thickness: 0.8, ior: 1.31, envMapIntensity: 1.2, clearcoat: 1, clearcoatRoughness: 0.05, attenuationColor: color('#cfe9ff'), attenuationDistance: 2, ...x })
    : new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.1, transparent: true, opacity: 0.55, clearcoat: 1, envMapIntensity: 1.6, ...x }),
  agua: (c = '#ffffff', x = {}) => (Q && Q.gpu)
    ? new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.0, transmission: 1, thickness: 0.15, ior: 1.33, envMapIntensity: 1.8, clearcoat: 1, ...x })
    : new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.02, transparent: true, opacity: 0.4, clearcoat: 1, envMapIntensity: 2.2, ...x }),
  arcilla: (c = '#f2b8a0', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), roughness: 0.86, metalness: 0, ...x }),
  papel: (c = '#f7f3ea', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), roughness: 0.95, metalness: 0, side: THREE.DoubleSide, ...x }),
  mate: (c = '#cccccc', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), roughness: 0.7, metalness: 0, ...x }),
  carton: (c = '#c89a63', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), roughness: 0.92, metalness: 0, ...x }),
  goma: (c = '#222222', x = {}) => new THREE.MeshStandardMaterial({ color: color(c), roughness: 0.9, metalness: 0, ...x }),
  liquido: (c = '#3b1f12', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.12, clearcoat: 1, ...x }),
  terciopelo: (c = '#7d2433', x = {}) => new THREE.MeshPhysicalMaterial({ color: color(c), roughness: 0.85, sheen: 1, sheenRoughness: 0.5, sheenColor: color(c).clone().lerp(new THREE.Color('#ffffff'), 0.4), ...x }),
  // emisivo: luces, pantallas, neones, ventanas. Intensidad > 1 → brilla (bloom).
  emisivo: (c = '#ffd27a', intensidad = 2, x = {}) => new THREE.MeshStandardMaterial({ color: '#000000', emissive: color(c), emissiveIntensity: intensidad, ...x }),
  // luz pura (sin sombreado), en HDR: lo más barato para bombillas y tubos
  luz: (c = '#ffd27a', intensidad = 4, x = {}) => new THREE.MeshBasicMaterial({ color: hdr(c, intensidad), ...x }),
  plano: (c = '#ffffff', x = {}) => new THREE.MeshBasicMaterial({ color: color(c), ...x }),
};

// ---------------------------------------------------------------------------
//  Geometrías: TODO con bisel por defecto (nada de aristas vivas)
// ---------------------------------------------------------------------------
function malla(geo, m) {
  const o = new THREE.Mesh(geo, m || mat.mate());
  o.castShadow = true; o.receiveShadow = true;
  return o;
}
// caja(w, h, d, mat, radio): sin radio → bisel automático (8 % del lado menor). radio: 0 → arista viva.
const caja = (w, h, d, m, radio, seg = 3) => {
  const r = radio === undefined ? Math.min(w, h, d) * 0.08 : radio;
  return malla(r > 0 ? new RoundedBoxGeometry(w, h, d, seg, Math.min(r, w / 2, h / 2, d / 2) * 0.999) : new THREE.BoxGeometry(w, h, d), m);
};
const cilindro = (rArr, rAb, alto, m, seg = 48, abierto = false) => malla(new THREE.CylinderGeometry(rArr, rAb, alto, seg, 1, abierto), m);
// cilindroBisel(radio, alto, mat, {bisel, seg}) → disco/pastilla/lata con los cantos redondeados
function perfilBisel(r, alto, b, pasos = 6) {
  b = Math.min(b, r * 0.5, alto * 0.5);
  const p = [[0, 0]];
  for (let i = 0; i <= pasos; i++) { const a = -Math.PI / 2 + (i / pasos) * Math.PI / 2; p.push([r - b + Math.cos(a) * b, b + Math.sin(a) * b]); }
  for (let i = 0; i <= pasos; i++) { const a = (i / pasos) * Math.PI / 2; p.push([r - b + Math.cos(a) * b, alto - b + Math.sin(a) * b]); }
  p.push([0, alto]);
  return p;
}
const cilindroBisel = (r, alto, m, op = {}) => {
  const o = torno(perfilBisel(r, alto, op.bisel ?? Math.min(r, alto) * 0.12), m, op.seg ?? 64);
  if (op.centrar !== false) o.geometry.translate(0, -alto / 2, 0);
  return o;
};
const esfera = (r, m, seg = 40) => malla(new THREE.SphereGeometry(r, seg, Math.round(seg * 0.75)), m);
const toro = (r, tubo_, m, arco = Math.PI * 2) => malla(new THREE.TorusGeometry(r, tubo_, 20, 64, arco), m);
const cono = (r, alto, m, seg = 40) => malla(new THREE.ConeGeometry(r, alto, seg), m);
const plano = (w, h, m) => { const o = malla(new THREE.PlaneGeometry(w, h), m); o.castShadow = false; return o; };
const torno = (perfil, m, seg = 64) => malla(new THREE.LatheGeometry(perfil.map(([r, y]) => new THREE.Vector2(r, y)), seg), m);
const tubo = (puntos, radio, m, seg = 64, cerrado = false) => malla(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(puntos.map(vec), cerrado), seg, radio, 12, cerrado), m);
function extruir(puntos, fondo_, m, bisel) {
  if (bisel === undefined) bisel = Math.min(0.02, fondo_ * 0.3);   // bisel por defecto, proporcionado al grosor
  const forma = puntos instanceof THREE.Shape ? puntos : new THREE.Shape(puntos.map(([x, y]) => new THREE.Vector2(x, y)));
  const geo = new THREE.ExtrudeGeometry(forma, { depth: fondo_, bevelEnabled: bisel > 0, bevelThickness: bisel, bevelSize: bisel, bevelSegments: 3, curveSegments: 24 });
  geo.translate(0, 0, -fondo_ / 2);
  return malla(geo, m);
}
function grupo(...hijos) { const gq = new THREE.Group(); hijos.forEach(h => gq.add(h)); return gq; }
function sombras(obj, proyecta = true, recibe = true) {
  obj.traverse(o => { if (o.isMesh) { o.castShadow = proyecta; o.receiveShadow = recibe; } });
  return obj;
}

// instancias(geo, mat, n, (i, o) => { o.pos=[..]; o.rot=[..]; o.esc=1|[..]; o.color='#..' }) → InstancedMesh
// Luego, para moverlas en pintar: inst.colocar(i, pos, rot, esc) y al final inst.listo()
function instancias(geo, m, n, cada) {
  const im = new THREE.InstancedMesh(geo, m, n);
  im.castShadow = true; im.receiveShadow = true; im.frustumCulled = false;
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3();
  im.colocar = (i, pos, rot = [0, 0, 0], esc = 1) => {
    p.set(...pos); e.set(...rot); q.setFromEuler(e);
    if (Array.isArray(esc)) s.set(...esc); else s.set(esc, esc, esc);
    m4.compose(p, q, s); im.setMatrixAt(i, m4);
  };
  im.listo = () => { im.instanceMatrix.needsUpdate = true; if (im.instanceColor) im.instanceColor.needsUpdate = true; };
  if (cada) {
    for (let i = 0; i < n; i++) {
      const o = { pos: [0, 0, 0], rot: [0, 0, 0], esc: 1 };
      cada(i, o);
      im.colocar(i, o.pos, o.rot, o.esc);
      if (o.color) im.setColorAt(i, color(o.color));
    }
    im.listo();
  }
  return im;
}

// textura2d(ancho, alto, (g, w, h) => { ...canvas 2D... }) → textura para pegar en 3D
function textura2d(ancho, alto, dibujar) {
  const c = document.createElement('canvas');
  c.width = ancho; c.height = alto;
  const gg = c.getContext('2d');
  dibujar(gg, ancho, alto);
  const tx = new THREE.CanvasTexture(c);
  tx.colorSpace = THREE.SRGBColorSpace;
  tx.anisotropy = 8;
  tx.needsUpdate = true;
  tx.userData.lienzo = c;
  return tx;
}

// ---------------------------------------------------------------------------
//  Texturas procedurales (deterministas): color + relieve + rugosidad
// ---------------------------------------------------------------------------
function ruidoValor(semilla, L) {            // ruido de valor que se repite cada L celdas (texturas sin costuras)
  const rnd = azar(semilla), tabla = new Float32Array(L * L);
  for (let i = 0; i < L * L; i++) tabla[i] = rnd();
  const s = x => x * x * (3 - 2 * x);
  return (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), fx = s(x - xi), fy = s(y - yi);
    const a = ((xi % L) + L) % L, b = ((yi % L) + L) % L, a1 = (a + 1) % L, b1 = (b + 1) % L;
    const v00 = tabla[b * L + a], v10 = tabla[b * L + a1], v01 = tabla[b1 * L + a], v11 = tabla[b1 * L + a1];
    return (v00 + (v10 - v00) * fx) + ((v01 + (v11 - v01) * fx) - (v00 + (v10 - v00) * fx)) * fy;
  };
}
function fbm(semilla, base = 4, octavas = 4) {
  const capas = Array.from({ length: octavas }, (_, o) => ruidoValor(semilla + o * 101, base << o));
  return (u, v) => { let s = 0, a = 0.5, n = 0; capas.forEach((f, o) => { s += f(u * (base << o), v * (base << o)) * a; n += a; a *= 0.5; }); return s / n; };
}
function lienzoDe(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
function texDeLienzo(c, srgb, rep) {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8;
  if (rep) t.repeat.set(rep[0], rep[1] ?? rep[0]);
  t.needsUpdate = true;
  return t;
}
// genera {map, normalMap, roughnessMap} a partir de funciones por píxel (u, v ∈ [0,1))
function texturaProcedural(op, fn) {
  const n = op.tam ?? 512, rep = op.repetir;
  const cC = lienzoDe(n, n), cN = lienzoDe(n, n), cR = lienzoDe(n, n);
  const dC = cC.getContext('2d').createImageData(n, n), dN = cN.getContext('2d').createImageData(n, n), dR = cR.getContext('2d').createImageData(n, n);
  const alt = new Float32Array(n * n);
  // el lienzo es sRGB: el color se escribe en sRGB (THREE.Color guarda lineal)
  const base = color(op.color || '#888888').clone().convertLinearToSRGB();
  const out = { c: [0, 0, 0], h: 0, r: 0.8 };
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const i = y * n + x;
    fn(x / n, y / n, out, base);
    dC.data[i * 4] = limitar(out.c[0]) * 255; dC.data[i * 4 + 1] = limitar(out.c[1]) * 255; dC.data[i * 4 + 2] = limitar(out.c[2]) * 255; dC.data[i * 4 + 3] = 255;
    const r = limitar(out.r) * 255; dR.data[i * 4] = r; dR.data[i * 4 + 1] = r; dR.data[i * 4 + 2] = r; dR.data[i * 4 + 3] = 255;
    alt[i] = out.h;
  }
  const f = op.relieve ?? 2;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const i = y * n + x;
    const dx = (alt[y * n + ((x + 1) % n)] - alt[y * n + ((x - 1 + n) % n)]) * f;
    const dy = (alt[((y + 1) % n) * n + x] - alt[((y - 1 + n) % n) * n + x]) * f;
    const l = Math.hypot(dx, dy, 1);
    dN.data[i * 4] = (-dx / l * 0.5 + 0.5) * 255; dN.data[i * 4 + 1] = (dy / l * 0.5 + 0.5) * 255; dN.data[i * 4 + 2] = (1 / l * 0.5 + 0.5) * 255; dN.data[i * 4 + 3] = 255;
  }
  cC.getContext('2d').putImageData(dC, 0, 0); cN.getContext('2d').putImageData(dN, 0, 0); cR.getContext('2d').putImageData(dR, 0, 0);
  return { map: texDeLienzo(cC, true, rep), normalMap: texDeLienzo(cN, false, rep), roughnessMap: texDeLienzo(cR, false, rep), lienzo: cC };
}
const srgbLin = c => { const k = new THREE.Color(c); return [k.r, k.g, k.b]; };
const texturas = {
  // cartón kraft con fibras, manchas y (si ondulado) las líneas de la onda
  carton(op = {}) {
    const fib = fbm(op.semilla ?? 11, 16, 3), man = fbm((op.semilla ?? 11) + 7, 3, 3);
    return texturaProcedural({ color: '#c39a66', relieve: 1.6, ...op }, (u, v, o, b) => {
      const f = fib(u * 1.0, v * 6.0), m = man(u, v), onda = op.ondulado ? 0.5 + 0.5 * Math.sin(u * Math.PI * 2 * (op.ondas ?? 60)) : 0.5;
      const k = 0.86 + 0.18 * f - 0.12 * Math.max(0, m - 0.6) + 0.04 * onda;
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k;
      o.h = f * 0.6 + onda * 0.5; o.r = 0.86 + 0.1 * f;
    });
  },
  // madera con vetas
  madera(op = {}) {
    const n1 = fbm(op.semilla ?? 21, 4, 4), n2 = fbm((op.semilla ?? 21) + 3, 24, 2);
    const claro = color(op.color || '#b07a4a').clone().convertLinearToSRGB(), oscuro = color(op.oscuro || '#6b4226').clone().convertLinearToSRGB();
    return texturaProcedural({ relieve: 1.2, ...op }, (u, v, o) => {
      const veta = Math.abs(Math.sin((v * (op.vetas ?? 9) + n1(u * 0.6, v) * 2.6) * Math.PI));
      const k = Math.pow(veta, 0.6) * 0.8 + n2(u * 0.3, v * 3) * 0.2;
      o.c[0] = oscuro.r + (claro.r - oscuro.r) * k; o.c[1] = oscuro.g + (claro.g - oscuro.g) * k; o.c[2] = oscuro.b + (claro.b - oscuro.b) * k;
      o.h = k * 0.4; o.r = 0.55 + 0.25 * (1 - k);
    });
  },
  // papel con fibras muy suaves
  papel(op = {}) {
    const n1 = fbm(op.semilla ?? 31, 24, 3), n2 = fbm((op.semilla ?? 31) + 5, 4, 2);
    return texturaProcedural({ color: '#f3eee4', relieve: 0.8, ...op }, (u, v, o, b) => {
      const k = 0.95 + 0.06 * n1(u, v) - 0.04 * n2(u, v);
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k; o.h = n1(u, v) * 0.5; o.r = 0.92;
    });
  },
  // tela con trama
  tela(op = {}) {
    const n1 = fbm(op.semilla ?? 41, 8, 3), hilos = op.hilos ?? 90;
    return texturaProcedural({ color: '#3b5a8a', relieve: 2.5, ...op }, (u, v, o, b) => {
      const a = Math.sin(u * Math.PI * 2 * hilos), c = Math.sin(v * Math.PI * 2 * hilos);
      const trama = (Math.floor(u * hilos) + Math.floor(v * hilos)) % 2 ? a * a : c * c;
      const k = 0.78 + 0.2 * trama + 0.08 * n1(u, v);
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k; o.h = trama; o.r = 0.9;
    });
  },
  // metal cepillado: rayas finas en una dirección (úsalo con metalness 1)
  cepillado(op = {}) {
    const n1 = fbm(op.semilla ?? 51, 2, 3), n2 = ruidoValor((op.semilla ?? 51) + 9, 512);
    return texturaProcedural({ color: '#c8ccd2', relieve: 0.6, ...op }, (u, v, o, b) => {
      const raya = n2(u * 4, v * 512) * 0.7 + n1(u, v) * 0.3;
      const k = 0.9 + 0.14 * raya;
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k; o.h = raya * 0.3; o.r = (op.rugosidad ?? 0.32) + 0.16 * (raya - 0.5);
    });
  },
  // asfalto (mojado con charcos si mojado > 0): charcos = oscuros y espejo; devuelve también .charcos (máscara)
  asfalto(op = {}) {
    const grano = ruidoValor(op.semilla ?? 61, 256), n1 = fbm((op.semilla ?? 61) + 1, 3, 4), n2 = fbm((op.semilla ?? 61) + 2, 12, 2);
    const moj = op.mojado ?? 0.5;
    const mask = lienzoDe(op.tam ?? 512, op.tam ?? 512), dm = mask.getContext('2d').createImageData(mask.width, mask.height);
    let idx = 0;
    const res = texturaProcedural({ color: '#2b2d33', relieve: 3, ...op }, (u, v, o, b) => {
      const gr = grano(u * 256, v * 256), ch = n1(u, v);
      const charco = limitar((ch - (0.62 - moj * 0.28)) / 0.06);
      const k = (0.75 + 0.5 * gr * gr + 0.15 * n2(u, v)) * (1 - 0.35 * charco);
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k;
      o.h = gr * (1 - charco) * 0.8; o.r = (0.82 - 0.25 * moj) * (1 - charco) + 0.04 * charco;
      const a = 255 * (1 - charco * 0.9);
      dm.data[idx++] = a; dm.data[idx++] = a; dm.data[idx++] = a; dm.data[idx++] = 255;
    });
    mask.getContext('2d').putImageData(dm, 0, 0);
    res.charcos = texDeLienzo(mask, false, op.repetir);
    return res;
  },
  // condensación: miles de gotitas (relieve + brillo). Úsalo en latas, botellas y vasos fríos:
  // material.normalMap = c.normalMap; material.roughnessMap = c.roughnessMap (repetir según el tamaño del objeto)
  condensacion(op = {}) {
    const n = op.tam ?? 1024, rnd = azar(op.semilla ?? 81);
    const c = lienzoDe(n, n), gg = c.getContext('2d');
    gg.fillStyle = '#000'; gg.fillRect(0, 0, n, n);
    gg.globalCompositeOperation = 'lighter';
    const gota = (x, y, r, k) => {
      for (const dx of [-n, 0, n]) for (const dy of [-n, 0, n]) {     // sin costuras
        if (x + dx < -r || x + dx > n + r || y + dy < -r || y + dy > n + r) continue;
        const gr = gg.createRadialGradient(x + dx - r * 0.25, y + dy - r * 0.25, 0, x + dx, y + dy, r);
        gr.addColorStop(0, `rgba(255,255,255,${k})`); gr.addColorStop(0.7, `rgba(255,255,255,${k * 0.55})`); gr.addColorStop(1, 'rgba(255,255,255,0)');
        gg.fillStyle = gr; gg.beginPath(); gg.ellipse(x + dx, y + dy, r, r * (1 + rnd() * 0.25), 0, 0, Math.PI * 2); gg.fill();
      }
    };
    const total = op.cantidad ?? 5200;
    for (let i = 0; i < total; i++) { const s = rnd(); gota(rnd() * n, rnd() * n, 1.2 + Math.pow(s, 3) * (op.grande ?? 9) * n / 1024, 0.5 + 0.5 * rnd()); }
    gg.globalCompositeOperation = 'source-over';
    const d = gg.getImageData(0, 0, n, n).data;
    const cN = lienzoDe(n, n), cR = lienzoDe(n, n);
    const dN = cN.getContext('2d').createImageData(n, n), dR = cR.getContext('2d').createImageData(n, n);
    const h = (x, y) => d[((((y + n) % n) * n) + ((x + n) % n)) * 4] / 255;
    const f = op.relieve ?? 3;
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const i = (y * n + x) * 4, dx = (h(x + 1, y) - h(x - 1, y)) * f, dy = (h(x, y + 1) - h(x, y - 1)) * f, l = Math.hypot(dx, dy, 1);
      dN.data[i] = (-dx / l * 0.5 + 0.5) * 255; dN.data[i + 1] = (dy / l * 0.5 + 0.5) * 255; dN.data[i + 2] = (1 / l * 0.5 + 0.5) * 255; dN.data[i + 3] = 255;
      const enGota = Math.min(1, h(x, y) * 3);
      const r = ((op.empanado ?? 0.42) * (1 - enGota) + 0.04 * enGota) * 255;
      dR.data[i] = r; dR.data[i + 1] = r; dR.data[i + 2] = r; dR.data[i + 3] = 255;
    }
    cN.getContext('2d').putImageData(dN, 0, 0); cR.getContext('2d').putImageData(dR, 0, 0);
    return { normalMap: texDeLienzo(cN, false, op.repetir), roughnessMap: texDeLienzo(cR, false, op.repetir) };
  },
  // ruido genérico (yeso, piedra, plástico gastado)
  ruido(op = {}) {
    const n1 = fbm(op.semilla ?? 71, op.escala ?? 8, 4);
    return texturaProcedural({ color: '#bbbbbb', relieve: 1.5, ...op }, (u, v, o, b) => {
      const k = 1 - (op.fuerza ?? 0.15) + 2 * (op.fuerza ?? 0.15) * n1(u, v);
      o.c[0] = b.r * k; o.c[1] = b.g * k; o.c[2] = b.b * k; o.h = n1(u, v); o.r = op.rugosidad ?? 0.7;
    });
  },
};
// superficie('carton'|'madera'|'papel'|'tela'|'cepillado'|'asfalto'|'ruido', {color, repetir:[x,y], ...}) → material listo
function superficie(tipo, op = {}) {
  const t = texturas[tipo](op);
  const extra = op.material || {};
  const metal = tipo === 'cepillado';
  const m = new (metal ? THREE.MeshPhysicalMaterial : THREE.MeshStandardMaterial)({
    map: t.map, normalMap: t.normalMap, roughnessMap: t.roughnessMap, roughness: 1, metalness: metal ? 1 : 0,
    normalScale: new THREE.Vector2(op.relieveMat ?? 1, op.relieveMat ?? 1), ...(metal ? { anisotropy: 0.6 } : {}), ...extra,
  });
  m.userData.texturas = t;
  return m;
}

// revelar(material, {eje:'u'|'v', color, fuerza, ancho, invertir}) → el material aparece barrido por una
// línea de luz (impresión, escaneo, «se dibuja»). El material necesita un map. Devuelve .p(0→1).
function revelar(m, op = {}) {
  const U = { uRev: { value: 0 }, uBordeColor: { value: hdr(op.color || '#ffd59a', 1) }, uBorde: { value: op.fuerza ?? 6 }, uAncho: { value: op.ancho ?? 0.012 } };
  const eje = (op.eje || 'u') === 'u' ? 'x' : 'y';
  const coord = op.invertir ? `(1.0 - vMapUv.${eje})` : `vMapUv.${eje}`;
  m.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, U);
    sh.fragmentShader = 'uniform float uRev; uniform vec3 uBordeColor; uniform float uBorde; uniform float uAncho;\n' + sh.fragmentShader
      .replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>\n if (${coord} > uRev + 0.0001) discard;`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>\n totalEmissiveRadiance += uBordeColor * uBorde * smoothstep(uRev - uAncho, uRev, ${coord}) * step(uRev, 0.9999);`);
  };
  m.customProgramCacheKey = () => 'revelar-' + eje + (op.invertir ? 'i' : '');
  m.needsUpdate = true;
  return { p(x) { U.uRev.value = limitar(x, 0, 1.001); }, uniforms: U };
}

// brilloBorde(material, {color, fuerza, potencia}) → los bordes del objeto brillan (fresnel). Hace que el agua,
// las burbujas y el vidrio se lean sobre fondos oscuros, como en los anuncios. Devuelve los uniforms.
function brilloBorde(m, op = {}) {
  const U = { uBordeC: { value: hdr(op.color || '#ffffff', op.fuerza ?? 1.5) }, uBordeP: { value: op.potencia ?? 3 } };
  const previo = m.onBeforeCompile;
  const clavePrevia = m.customProgramCacheKey ? m.customProgramCacheKey() : '';
  m.onBeforeCompile = (sh, r) => {
    if (previo) previo(sh, r);
    Object.assign(sh.uniforms, U);
    sh.fragmentShader = 'uniform vec3 uBordeC; uniform float uBordeP;\n' + sh.fragmentShader.replace('#include <emissivemap_fragment>',
      '#include <emissivemap_fragment>\n { float frs = pow(1.0 - abs(dot(normalize(normal), normalize(vViewPosition))), uBordeP); totalEmissiveRadiance += uBordeC * frs; }');
  };
  m.customProgramCacheKey = () => clavePrevia + '|borde';
  m.needsUpdate = true;
  return U;
}

// pegatina(dibujar(g, w, h), {ancho, alto, px, borde, curva}) → plano troquelado con borde blanco y brillo
function pegatina(dibujar, op = {}) {
  const px = op.px ?? 512, w = op.ancho ?? 1, h = op.alto ?? 1;
  const cw = Math.round(px * Math.max(1, w / h)), ch = Math.round(px * Math.max(1, h / w));
  const arte = lienzoDe(cw, ch); dibujar(arte.getContext('2d'), cw, ch);
  const tx = textura2d(cw, ch, (gg) => {
    const b = (op.borde ?? 0.05) * Math.min(cw, ch);
    if (b > 0) {   // borde troquelado: el dibujo dilatado en blanco
      const sil = lienzoDe(cw, ch), gs = sil.getContext('2d');
      gs.drawImage(arte, 0, 0); gs.globalCompositeOperation = 'source-in'; gs.fillStyle = op.colorBorde || '#ffffff'; gs.fillRect(0, 0, cw, ch);
      for (let i = 0; i < 24; i++) { const a = i / 24 * Math.PI * 2; gg.drawImage(sil, Math.cos(a) * b, Math.sin(a) * b); }
    }
    gg.drawImage(arte, 0, 0);
  });
  const geo = new THREE.PlaneGeometry(w, h, op.curva ? 32 : 1, 1);
  if (op.curva) {     // se dobla sobre un cilindro de ese radio (pegatina en una lata, en un tubo)
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) { const x = p.getX(i), a = x / op.curva; p.setX(i, Math.sin(a) * op.curva); p.setZ(i, Math.cos(a) * op.curva - op.curva); }
    geo.computeVertexNormals();
  }
  const m = new THREE.MeshPhysicalMaterial({ map: tx, transparent: true, alphaTest: 0.4, roughness: op.rugosidad ?? 0.35, clearcoat: op.brillo ?? 0.6, clearcoatRoughness: 0.2, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2 });
  const o = new THREE.Mesh(geo, m);
  o.receiveShadow = true; o.castShadow = false;
  return o;
}
// etiquetaCilindro(textura, {radio, alto, arco, desde, y}) → trozo de cilindro con la textura (etiquetas de latas, botes)
function etiquetaCilindro(tx, op = {}) {
  const arco = op.arco ?? Math.PI * 2;
  // centro de la textura (u = 0,5) mirando a +z (de frente a la cámara por defecto)
  const geo = new THREE.CylinderGeometry(op.radio ?? 0.5, op.radio ?? 0.5, op.alto ?? 1, 128, 1, true, op.desde ?? -arco / 2, arco);
  const m = new THREE.MeshPhysicalMaterial({ map: tx, transparent: !!op.transparente, alphaTest: op.transparente ? 0.3 : 0, roughness: op.rugosidad ?? 0.3, clearcoat: op.brillo ?? 0.8, clearcoatRoughness: 0.12, metalness: op.metal ?? 0, side: THREE.FrontSide, ...(op.material || {}) });
  const o = new THREE.Mesh(geo, m);
  o.position.y = op.y ?? 0;
  o.receiveShadow = true; o.castShadow = true;
  return o;
}

// ---------------------------------------------------------------------------
//  Texto 3D (Archivo Black, con tildes y eñes) y neón de verdad
// ---------------------------------------------------------------------------
function texto3d(texto, op = {}) {
  const geo = new TextGeometry(texto, {
    font: fuente3d, size: op.tam ?? 1, depth: op.fondo ?? 0.35, curveSegments: op.curvas ?? 8,
    bevelEnabled: (op.bisel ?? 0.03) > 0, bevelThickness: op.bisel ?? 0.03, bevelSize: (op.bisel ?? 0.03) * 0.8, bevelSegments: 3,
  });
  geo.computeBoundingBox();
  const bb = geo.boundingBox;
  if (op.centrar !== false) geo.translate(-(bb.max.x + bb.min.x) / 2, -(bb.max.y + bb.min.y) / 2, -(bb.max.z + bb.min.z) / 2);
  return malla(geo, op.mat || mat.plastico('#ffffff'));
}

function letras3d(texto, op = {}) {
  const tam = op.tam ?? 1, gq = new THREE.Group();
  const escala = tam / fuente3d.data.resolution;
  let x = 0;
  const letras = [];
  [...texto].forEach((ch, i) => {
    const glifo = fuente3d.data.glyphs[ch] || fuente3d.data.glyphs['?'];
    const avance = (glifo ? glifo.ha : fuente3d.data.resolution * 0.5) * escala + (op.espacio ?? 0.04) * tam;
    if (ch.trim()) {
      const m = Array.isArray(op.mats) ? op.mats[i % op.mats.length] : (op.mat || mat.plastico('#ffffff'));
      const l = texto3d(ch, { ...op, mat: m, centrar: false });
      l.geometry.computeBoundingBox();
      const bb = l.geometry.boundingBox;
      const cx = (bb.max.x + bb.min.x) / 2, cy = (bb.max.y + bb.min.y) / 2;
      l.geometry.translate(-cx, -cy, -(op.fondo ?? 0.35) / 2);
      l.position.set(x + cx, cy, 0);
      l.userData.letra = ch;
      letras.push(l);
      gq.add(l);
    }
    x += avance;
  });
  const ancho = x - (op.espacio ?? 0.04) * tam;
  letras.forEach(l => { l.position.x -= ancho / 2; l.position.y -= tam * 0.36; base(l); });
  gq.userData.letras = letras;
  gq.userData.ancho = ancho;
  return gq;
}

// neon(puntos, {color, grosor, intensidad, cerrado}) → tubo de neón (brilla con el bloom)
function neon(puntos, op = {}) {
  const c = op.color || '#ff2f72';
  const o = tubo(puntos, op.grosor ?? 0.025, mat.luz(mezclaBlanco(c, 0.35), op.intensidad ?? 6), op.seg ?? Math.max(32, puntos.length * 8), !!op.cerrado);
  o.castShadow = false; o.receiveShadow = false;
  o.userData.neon = true;
  return o;
}
function mezclaBlanco(c, k) { return color(c).clone().lerp(new THREE.Color('#ffffff'), k); }
// neonTexto('CINE', {tam, color, grosor, intensidad, soporte}) → letras hechas con tubo de neón (contorno de la letra)
function neonTexto(texto, op = {}) {
  const tam = op.tam ?? 1, gq = new THREE.Group();
  const formas = fuente3d.generateShapes(texto, tam);
  const m = mat.luz(mezclaBlanco(op.color || '#ff2f72', 0.3), op.intensidad ?? 6);
  const grosor = op.grosor ?? tam * 0.035;
  const caja_ = new THREE.Box2();
  formas.forEach(f => f.getPoints(4).forEach(p => caja_.expandByPoint(p)));
  const cx = (caja_.max.x + caja_.min.x) / 2, cy = (caja_.max.y + caja_.min.y) / 2;
  const contorno = pts => {
    if (pts.length < 3) return;
    const v = pts.map(p => new THREE.Vector3(p.x - cx, p.y - cy, 0));
    const geo = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(v, true, 'catmullrom', 0.1), Math.max(24, v.length * 3), grosor, 8, true);
    const o = new THREE.Mesh(geo, m); o.userData.neon = true;
    gq.add(o);
  };
  formas.forEach(f => {
    contorno(f.getPoints(op.detalle ?? 6));
    f.holes.forEach(h => contorno(h.getPoints(op.detalle ?? 6)));
  });
  gq.userData.material = m;
  gq.userData.ancho = caja_.max.x - caja_.min.x;
  return gq;
}

// ---------------------------------------------------------------------------
//  Personajes 3D estilizados agnósticos al tema (stop-motion / diorama / escultórico)
//  Sirve para cualquier narrativa: negocios, historia, ciencia, calle, crónicas o relatos bíblicos.
//  Evita el valle inquietante de maniquíes realistas y elimina escenarios vacíos.
// ---------------------------------------------------------------------------
function _crearPropPersonaje(tipo, flat) {
  const g = new THREE.Group();
  const sh = flat ? { flatShading: true } : {};
  const mMad = mat.mate('#5c3c22', { roughness: 0.85, ...sh });
  const mBr = mat.metal('#a6793b', { roughness: 0.34, metalness: 0.86, ...sh });
  const mOro = mat.metal('#e2b354', { roughness: 0.25, metalness: 0.92, ...sh });
  const mOsc = mat.mate('#23262e', { roughness: 0.65, ...sh });

  if (tipo === 'lanza') {
    const asta = cilindro(0.022, 0.024, 2.05, mMad, flat ? 7 : 10);
    asta.position.y = 0.52;
    const casq = cilindro(0.030, 0.026, 0.14, mOro, flat ? 7 : 10);
    casq.position.y = 1.56;
    const hoja = cono(0.068, 0.42, mBr, flat ? 4 : 6);
    hoja.scale.set(1.0, 1.0, 0.38);
    hoja.position.y = 1.82;
    g.add(asta, casq, hoja);
  } else if (tipo === 'baston') {
    const palo = cilindro(0.024, 0.028, 1.68, mMad, flat ? 7 : 10);
    palo.position.y = 0.28;
    const gancho = toro(0.09, 0.022, mMad, Math.PI * 1.15);
    gancho.position.set(0.09, 1.10, 0);
    g.add(palo, gancho);
  } else if (tipo === 'antorcha') {
    const palo = cilindro(0.024, 0.028, 0.68, mMad, 8);
    palo.position.y = 0.22;
    const copa = cono(0.085, 0.14, mBr, 10);
    copa.rotation.x = Math.PI;
    copa.position.y = 0.56;
    const llama = cono(0.075, 0.24, mat.luz('#ff9632', 6.5), 8);
    llama.position.y = 0.72;
    llama.castShadow = false;
    g.add(palo, copa, llama);
    g.userData.llama = llama;
  } else if (tipo === 'copa') {
    const copa = torno([[0.045, 0], [0.016, 0.05], [0.055, 0.13], [0.062, 0.19]], mOro);
    copa.position.y = -0.02;
    g.add(copa);
  } else if (tipo === 'maletin') {
    const body = caja(0.10, 0.30, 0.42, mOsc, 0.02);
    body.position.set(0, -0.18, 0);
    const asa = toro(0.055, 0.012, mBr, Math.PI);
    asa.rotation.y = Math.PI / 2;
    asa.position.set(0, -0.02, 0);
    g.add(body, asa);
  } else if (tipo === 'libro') {
    const tapa = caja(0.05, 0.24, 0.18, mat.mate('#6b2820', { roughness: 0.75, ...sh }), 0.01);
    const hojas = caja(0.036, 0.22, 0.165, mat.mate('#efe6d2', { roughness: 0.9, ...sh }), 0.005);
    hojas.position.z = 0.008;
    g.add(tapa, hojas);
  } else if (tipo === 'tablet') {
    const marco = caja(0.022, 0.28, 0.20, mOsc, 0.008);
    const pant = plano(0.17, 0.24, mat.luz('#6ec8ff', 2.2));
    pant.rotation.y = Math.PI / 2;
    pant.position.x = 0.013;
    g.add(marco, pant);
  } else if (tipo === 'microfono') {
    const mango = cilindro(0.016, 0.013, 0.18, mOsc, 10);
    mango.position.y = 0.04;
    const rejilla = esfera(0.034, mat.metal('#cfd4dc', { roughness: 0.35 }), 12);
    rejilla.position.y = 0.15;
    g.add(mango, rejilla);
  }
  return g;
}

function personaje(op = {}) {
  const alto = op.alto ?? 1.70;
  const estilo = op.estilo || 'diorama'; // 'diorama' | 'escultorico' | 'maqueta'
  const flat = estilo === 'escultorico';
  const seg = flat ? 7 : 14;
  const vestuario = op.vestuario || 'casual'; // 'tunica' | 'traje' | 'casual' | 'abrigo' | 'uniforme'
  const tipoCabeza = op.cabeza || 'pelo';     // 'pelo' | 'turbante' | 'velo' | 'gorra' | 'casco' | 'calvo'
  const sh = flat ? { flatShading: true } : {};

  const mPiel = new THREE.MeshStandardMaterial({ color: op.piel || '#d6a47e', roughness: 0.62, ...sh });
  const mRopa = new THREE.MeshStandardMaterial({ color: op.ropa || '#4c5870', roughness: 0.78, ...sh });
  const mSec = new THREE.MeshStandardMaterial({ color: op.ropaSec || '#2a3040', roughness: 0.80, ...sh });
  const mAcento = new THREE.MeshStandardMaterial({ color: op.acento || '#c99742', roughness: 0.65, ...sh });
  const mPelo = new THREE.MeshStandardMaterial({ color: op.pelo || '#291d16', roughness: 0.85, ...sh });
  const mCab = new THREE.MeshStandardMaterial({ color: op.colorCabeza || op.acento || '#d6c6a8', roughness: 0.76, ...sh });
  const mCalzado = new THREE.MeshStandardMaterial({ color: op.calzado || '#241a14', roughness: 0.72, ...sh });

  const raiz = new THREE.Group();
  const cuerpo = new THREE.Group(); // pivote de cadera (y = 0.86 en escala 1.70m)
  cuerpo.position.y = 0.86;
  raiz.add(cuerpo);

  // ---------- Piernas articuladas (y=0.86 hacia abajo hasta y=0) ----------
  const piernaIzq = new THREE.Group(), piernaDer = new THREE.Group();
  [piernaIzq, piernaDer].forEach((pg, idx) => {
    const lado = idx === 0 ? -1 : 1;
    if (vestuario === 'tunica') {
      // Bajo túnica larga: solo tobillos/sandalias debajo del dobladillo (cero clipping con la tela!)
      const tobillo = malla(new THREE.CapsuleGeometry(0.052, 0.16, 4, seg), mPiel);
      tobillo.position.y = -0.71;
      const pie = caja(0.11, 0.08, 0.21, mCalzado, 0.025);
      pie.position.set(0, -0.82, 0.045);
      pg.add(tobillo, pie);
    } else {
      const muslo = malla(new THREE.CapsuleGeometry(0.086, 0.54, 4, seg), mSec);
      muslo.position.y = -0.40;
      const pie = caja(0.11, 0.08, 0.21, mCalzado, 0.025);
      pie.position.set(0, -0.82, 0.045);
      pg.add(muslo, pie);
    }
    pg.position.set(lado * 0.105, 0.86, 0);
    raiz.add(pg);
  });

  // ---------- Torso + vestuario ----------
  if (vestuario === 'tunica' || vestuario === 'abrigo') {
    const perfil = vestuario === 'tunica'
      ? [[0.0, 0.52], [0.19, 0.50], [0.21, 0.34], [0.19, 0.14], [0.24, -0.22], [0.30, -0.74], [0.0, -0.74]]
      : [[0.0, 0.52], [0.20, 0.50], [0.22, 0.32], [0.19, 0.10], [0.23, -0.25], [0.26, -0.52], [0.0, -0.52]];
    const geoT = new THREE.LatheGeometry(perfil.map(([r, y]) => new THREE.Vector2(r, y)), seg);
    const tunica = malla(geoT, mRopa);
    tunica.scale.set(1.0, 1.0, vestuario === 'tunica' ? 0.92 : 0.82);
    cuerpo.add(tunica);

    // Faja / cinturón con volumen
    const faja = cilindro(0.202, 0.202, 0.11, mAcento, seg);
    faja.scale.set(1.0, 1.0, vestuario === 'tunica' ? 0.92 : 0.82);
    faja.position.y = 0.10;
    cuerpo.add(faja);

    // Banda diagonal opcional (sacerdote, noble o bufanda)
    if (op.banda) {
      const banda = caja(0.085, 0.54, 0.34, mAcento, 0.02);
      banda.position.set(0, 0.30, 0);
      banda.rotation.z = 0.42;
      cuerpo.add(banda);
    }
    if (op.capa) {
      const mCapa = new THREE.MeshStandardMaterial({ color: op.colorCapa || op.acento || '#6e2329', roughness: 0.82, ...sh });
      // En Three.js theta=0 apunta a +Z (pecho) y theta=PI apunta a -Z (espalda): cubrir solo la espalda!
      const capaGeo = new THREE.CylinderGeometry(0.18, 0.34, 1.12, seg, 1, true, Math.PI * 0.58, Math.PI * 0.84);
      const capaM = malla(capaGeo, mCapa);
      capaM.material.side = THREE.DoubleSide;
      capaM.position.set(0, -0.04, -0.04);
      cuerpo.add(capaM);
    }
  } else {
    // Traje, casual o uniforme
    const torsoGeo = new THREE.LatheGeometry(
      [[0.0, 0.52], [0.21, 0.50], [0.22, 0.34], [0.18, 0.04], [0.19, -0.06], [0.0, -0.06]].map(([r, y]) => new THREE.Vector2(r, y)),
      seg
    );
    const torso = malla(torsoGeo, mRopa);
    torso.scale.set(1.05, 1.0, 0.72);
    cuerpo.add(torso);

    if (vestuario === 'traje') {
      const camisa = caja(0.10, 0.24, 0.04, mat.mate('#f2efe8', sh), 0.01);
      camisa.position.set(0, 0.38, 0.145);
      const corbata = caja(0.042, 0.22, 0.045, mAcento, 0.008);
      corbata.position.set(0, 0.32, 0.152);
      cuerpo.add(camisa, corbata);
    } else if (vestuario === 'uniforme') {
      const cint = caja(0.39, 0.07, 0.28, mSec, 0.015);
      cint.position.y = 0.04;
      const insig = caja(0.06, 0.06, 0.02, mAcento, 0.008);
      insig.position.set(0.09, 0.37, 0.155);
      cuerpo.add(cint, insig);
    }
  }

  // Hombros redondeados
  const hombros = esfera(0.21, mRopa, seg);
  hombros.scale.set(1.18, 0.42, 0.78);
  hombros.position.y = 0.48;
  cuerpo.add(hombros);

  // ---------- Brazos y manos articulados (pivote en hombro) ----------
  const brazoIzq = new THREE.Group(), brazoDer = new THREE.Group();
  const manoIzq = new THREE.Group(), manoDer = new THREE.Group();
  [
    [brazoIzq, manoIzq, -1],
    [brazoDer, manoDer, 1],
  ].forEach(([bg, mg, lado]) => {
    const manga = malla(new THREE.CapsuleGeometry(0.064, 0.38, 4, seg), mRopa);
    manga.position.y = -0.22;
    const mano = esfera(0.056, mPiel, seg);
    mano.position.y = -0.48;
    mg.position.set(0, -0.48, 0.02);
    bg.add(manga, mano, mg);
    bg.position.set(lado * 0.265, 0.46, 0);
    cuerpo.add(bg);
  });

  // ---------- Cabeza estilizada (pivote en cuello) ----------
  const cabeza = new THREE.Group();
  cabeza.position.set(0, 0.56, 0);
  const cuello = cilindro(0.068, 0.076, 0.10, mPiel, seg);
  cuello.position.y = 0.04;
  const craneo = esfera(0.152, mPiel, seg);
  craneo.scale.set(0.92, 1.06, 0.98);
  craneo.position.y = 0.19;
  cabeza.add(cuello, craneo);

  // Rasgos mínimos elegantes (nariz sutil + ojos opcionales sin valle inquietante)
  const nariz = cono(0.022, 0.05, mPiel, 6);
  nariz.rotation.x = Math.PI / 2;
  nariz.position.set(0, 0.18, 0.155);
  cabeza.add(nariz);

  if (op.ojos !== false) {
    const mOjo = mat.mate('#1a1410', { roughness: 0.35 });
    [-0.048, 0.048].forEach(ox => {
      const ojo = esfera(0.015, mOjo, 8);
      ojo.position.set(ox, 0.205, 0.136);
      const ceja = caja(0.044, 0.012, 0.014, mPelo, 0.004);
      ceja.position.set(ox, 0.232, 0.138);
      cabeza.add(ojo, ceja);
    });
  }

  if (op.barba) {
    const barba = esfera(0.138, mPelo, seg);
    barba.scale.set(0.94, 0.78, 0.85);
    barba.position.set(0, 0.115, 0.055);
    cabeza.add(barba);
  }

  if (tipoCabeza === 'pelo') {
    const pelo = malla(new THREE.SphereGeometry(0.162, seg, Math.max(6, Math.floor(seg * 0.6)), 0, Math.PI * 2, 0, Math.PI * 0.58), mPelo);
    pelo.position.set(0, 0.205, -0.012);
    pelo.rotation.x = -0.26;
    cabeza.add(pelo);
  } else if (tipoCabeza === 'turbante') {
    const baseT = toro(0.132, 0.055, mCab, Math.PI * 2);
    baseT.rotation.x = Math.PI / 2 - 0.15;
    baseT.position.set(0, 0.265, -0.005);
    const copaT = esfera(0.145, mCab, seg);
    copaT.scale.set(1.02, 0.76, 1.02);
    copaT.position.set(0, 0.295, -0.005);
    const bandaT = toro(0.142, 0.018, mAcento, Math.PI * 2);
    bandaT.rotation.x = Math.PI / 2 - 0.15;
    bandaT.position.set(0, 0.245, -0.002);
    cabeza.add(baseT, copaT, bandaT);
  } else if (tipoCabeza === 'velo') {
    const capucha = malla(new THREE.SphereGeometry(0.172, seg, 10, 0, Math.PI * 2, 0, Math.PI * 0.65), mCab);
    capucha.position.set(0, 0.205, -0.015);
    capucha.rotation.x = -0.30;
    const caida = malla(new THREE.CylinderGeometry(0.165, 0.26, 0.52, seg, 1, true, Math.PI * 0.55, Math.PI * 1.9), mCab);
    caida.material.side = THREE.DoubleSide;
    caida.position.set(0, -0.04, -0.03);
    const borde = toro(0.155, 0.016, mAcento, Math.PI * 1.3);
    borde.rotation.set(0.35, -Math.PI * 0.15, Math.PI * 0.35);
    borde.position.set(0, 0.22, 0.04);
    cabeza.add(capucha, caida, borde);
  } else if (tipoCabeza === 'gorra') {
    const domo = malla(new THREE.SphereGeometry(0.162, seg, 8, 0, Math.PI * 2, 0, Math.PI * 0.52), mCab);
    domo.position.set(0, 0.215, 0);
    const visera = caja(0.22, 0.022, 0.16, mCab, 0.008);
    visera.position.set(0, 0.22, 0.14);
    cabeza.add(domo, visera);
  } else if (tipoCabeza === 'casco') {
    const casco = malla(new THREE.SphereGeometry(0.178, seg, 10, 0, Math.PI * 2, 0, Math.PI * 0.58), mCab);
    casco.position.set(0, 0.21, 0);
    const cresta = caja(0.05, 0.06, 0.28, mAcento, 0.012);
    cresta.position.set(0, 0.37, 0);
    cabeza.add(casco, cresta);
  }

  cuerpo.add(cabeza);

  // ---------- Props opcionales en manos ----------
  let propDerObj = null, propIzqObj = null;
  if (op.prop) {
    propDerObj = typeof op.prop === 'string' ? _crearPropPersonaje(op.prop, flat) : op.prop;
    manoDer.add(propDerObj);
  }
  if (op.propIzq) {
    propIzqObj = typeof op.propIzq === 'string' ? _crearPropPersonaje(op.propIzq, flat) : op.propIzq;
    manoIzq.add(propIzqObj);
  }

  raiz.scale.setScalar(alto / 1.70);

  // ---------- Animación corporal determinista (seek-safe) ----------
  const faseBase = op.fase ?? 0;
  function animar(t, a = {}) {
    const modo = a.modo || 'quieto';
    const vel = a.velocidad ?? 1.0;
    const f = (t * vel) + (a.fase ?? faseBase);
    const amp = a.amplitud ?? 1.0;

    // Reset limpio de pose base
    cuerpo.position.y = 0.86;
    cuerpo.rotation.set(0, 0, 0);
    cabeza.rotation.set(0, a.giroCabeza ?? 0, 0);
    brazoIzq.rotation.set(0, 0, 0.08);
    brazoDer.rotation.set(0, 0, -0.08);
    manoIzq.rotation.set(0, 0, 0);
    manoDer.rotation.set(0, 0, 0);
    piernaIzq.rotation.set(0, 0, 0);
    piernaDer.rotation.set(0, 0, 0);
    piernaIzq.position.set(-0.115, 0.86, 0);
    piernaDer.position.set(0.115, 0.86, 0);

    if (modo === 'quieto') {
      cuerpo.position.y = 0.86 + Math.sin(f * 2.1) * 0.012 * amp;
      cabeza.rotation.y += Math.sin(f * 0.9) * 0.10 * amp;
      cabeza.rotation.x = Math.sin(f * 1.3) * 0.04 * amp;
      brazoIzq.rotation.x = Math.sin(f * 1.4) * 0.05 * amp;
      brazoDer.rotation.x = -Math.sin(f * 1.4) * 0.05 * amp;
    } else if (modo === 'caminar' || modo === 'correr') {
      const w = modo === 'correr' ? 9.5 : 5.4;
      const s = Math.sin(f * w) * (modo === 'correr' ? (vestuario === 'tunica' ? 0.34 : 0.72) : (vestuario === 'tunica' ? 0.24 : 0.42)) * amp;
      piernaIzq.rotation.x = s;
      piernaDer.rotation.x = -s;
      brazoIzq.rotation.x = -s * (vestuario === 'tunica' ? 1.45 : 0.85);
      brazoDer.rotation.x = s * (vestuario === 'tunica' ? 1.45 : 0.85);
      cuerpo.position.y = 0.86 + Math.abs(Math.sin(f * w)) * (modo === 'correr' ? 0.06 : 0.032);
      cuerpo.rotation.x = modo === 'correr' ? 0.18 : 0.05;
      cuerpo.rotation.y = Math.sin(f * w) * 0.06;
    } else if (modo === 'arrodillado' || modo === 'postrado') {
      const profundo = modo === 'postrado';
      // Rodillas apoyadas en el suelo, pantorrillas dobladas hacia ATRÁS (-Z) y torso inclinado al frente (+Z)
      cuerpo.position.y = profundo ? 0.46 : 0.58;
      cuerpo.rotation.x = (profundo ? 0.95 : 0.36) + Math.sin(f * 1.8) * 0.035 * amp;
      cabeza.rotation.x = (profundo ? 0.40 : 0.38) + Math.sin(f * 1.8 + 0.6) * 0.04;
      piernaIzq.position.set(-0.115, 0.24, -0.08);
      piernaDer.position.set(0.115, 0.24, -0.08);
      piernaIzq.rotation.x = -1.48;
      piernaDer.rotation.x = -1.48;
      brazoIzq.rotation.set(profundo ? -1.15 : -0.62, 0.22, 0.20);
      brazoDer.rotation.set(profundo ? -1.15 : -0.62, -0.22, -0.20);
    } else if (modo === 'alzar') {
      cuerpo.position.y = 0.86 + Math.sin(f * 2.4) * 0.015;
      cuerpo.rotation.x = -0.05;
      brazoDer.rotation.set(-2.35 + Math.sin(f * 2.4) * 0.06, 0, -0.20);
      // Compensar orientación de la mano para que lanza/antorcha/copa apunten SIEMPRE hacia arriba!
      manoDer.rotation.x = 2.15;
      brazoIzq.rotation.set(-0.38, 0, 0.22);
      cabeza.rotation.x = -0.14;
    } else if (modo === 'hablar') {
      cuerpo.position.y = 0.86 + Math.sin(f * 2.6) * 0.012;
      cabeza.rotation.y += Math.sin(f * 2.2) * 0.16 * amp;
      cabeza.rotation.x = Math.sin(f * 3.1) * 0.06 * amp;
      brazoDer.rotation.set(-0.65 + Math.sin(f * 4.2) * 0.22 * amp, 0, -0.18);
      brazoIzq.rotation.set(-0.42 + Math.cos(f * 3.5) * 0.16 * amp, 0, 0.16);
    } else if (modo === 'asombro') {
      cuerpo.rotation.x = -0.08;
      brazoIzq.rotation.set(-0.55, 0, 0.42);
      brazoDer.rotation.set(-0.55, 0, -0.42);
      cabeza.rotation.y += Math.sin(f * 1.5) * 0.08;
    }

    if (a.elevaBrazoDer !== undefined) brazoDer.rotation.x += a.elevaBrazoDer;
    if (a.elevaBrazoIzq !== undefined) brazoIzq.rotation.x += a.elevaBrazoIzq;
    if (propDerObj && propDerObj.userData.llama) {
      const p = 0.88 + 0.18 * Math.sin(t * 11 + faseBase);
      propDerObj.userData.llama.scale.set(1, p, 1);
    }
  }

  raiz.cuerpo = cuerpo;
  raiz.cabeza = cabeza;
  raiz.brazoIzq = brazoIzq;
  raiz.brazoDer = brazoDer;
  raiz.manoIzq = manoIzq;
  raiz.manoDer = manoDer;
  raiz.piernaIzq = piernaIzq;
  raiz.piernaDer = piernaDer;
  raiz.animar = animar;
  animar(0, { modo: op.modo || 'quieto' });
  return raiz;
}

// ---------------------------------------------------------------------------
//  Partículas deterministas: vapor, motas (bokeh), chispas, burbujas, gotas, confeti
// ---------------------------------------------------------------------------
let texturaHumo = null;
function spriteSuave() {
  if (texturaHumo) return texturaHumo;
  texturaHumo = textura2d(128, 128, (gg, w) => {
    const r = gg.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.45, 'rgba(255,255,255,0.45)'); r.addColorStop(1, 'rgba(255,255,255,0)');
    gg.fillStyle = r; gg.fillRect(0, 0, w, w);
  });
  return texturaHumo;
}
function vapor(op = {}) {
  const n = op.cantidad ?? 40, rnd = azar(op.semilla ?? 7);
  const origen = vec(op.origen || [0, 0, 0]);
  const pos = new Float32Array(n * 3), col = new Float32Array(n * 4);
  const fases = Array.from({ length: n }, () => ({ f: rnd(), a: rnd() * Math.PI * 2, r: rnd(), v: 0.7 + rnd() * 0.6 }));
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.BufferAttribute(col, 4));
  const m = new THREE.PointsMaterial({ size: op.tam ?? 0.35, map: spriteSuave(), transparent: true, depthWrite: false, vertexColors: true, sizeAttenuation: true });
  const pts = new THREE.Points(geo, m);
  const c = color(op.color || '#ffffff');
  const alto = op.altura ?? 1.4, ancho = op.ancho ?? 0.25, vel = op.velocidad ?? 0.5, opac = op.opacidad ?? 0.55;
  pts.frustumCulled = false;
  pts.pintar = (t, fuerza = 1) => {
    fases.forEach((q, i) => {
      const u = ((t * vel * q.v + q.f) % 1 + 1) % 1;
      const abre = ancho * (0.3 + u);
      pos[i * 3] = origen.x + Math.sin(q.a + t * 1.3 * q.v + u * 3) * abre * (0.5 + q.r);
      pos[i * 3 + 1] = origen.y + u * alto;
      pos[i * 3 + 2] = origen.z + Math.cos(q.a + t * 1.1) * abre * 0.6 * q.r;
      col[i * 4] = c.r; col[i * 4 + 1] = c.g; col[i * 4 + 2] = c.b; col[i * 4 + 3] = Math.sin(Math.PI * u) * opac * fuerza;
    });
    geo.attributes.position.needsUpdate = true; geo.attributes.color.needsUpdate = true;
  };
  return pts;
}

// particulas({tipo, cantidad, centro, zona:[ancho, alto, fondo], color(es), tam, velocidad, semilla, intensidad})
//   tipo: 'motas' (puntos de luz que flotan: con desenfoque → bokeh), 'chispas', 'burbujas', 'gotas', 'confeti'
//   → objeto con .pintar(t, fuerza) (llámalo en pintar)
function particulas(op = {}) {
  const tipo = op.tipo || 'motas', n = op.cantidad ?? 60, rnd = azar(op.semilla ?? 9);
  const c0 = vec(op.centro || [0, 1, 0]), [zx, zy, zz] = op.zona || [6, 3, 4];
  const cols = (Array.isArray(op.colores) ? op.colores : [op.color || (tipo === 'chispas' ? '#ffb347' : '#ffffff')]).map(color);
  const tam = op.tam ?? ({ motas: 0.03, chispas: 0.012, burbujas: 0.05, gotas: 0.03, confeti: 0.06 }[tipo]);
  let geo, m;
  if (tipo === 'motas') { geo = new THREE.IcosahedronGeometry(1, 2); m = new THREE.MeshBasicMaterial({ color: '#ffffff' }); }
  else if (tipo === 'chispas') { geo = new THREE.BoxGeometry(1, 1, 1); m = new THREE.MeshBasicMaterial({ color: '#ffffff' }); }
  else if (tipo === 'burbujas') { geo = new THREE.SphereGeometry(1, 24, 16); m = mat.agua('#ffffff', { thickness: 0.0, ior: 1.0, iridescence: 0.9, iridescenceIOR: 1.3, iridescenceThicknessRange: [180, 520], envMapIntensity: 3 }); }
  else if (tipo === 'gotas') { geo = new THREE.SphereGeometry(1, 16, 12); m = mat.agua('#ffffff', { thickness: 0.1 }); }
  else { geo = new THREE.PlaneGeometry(1, 0.6); m = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, roughness: 0.5, color: '#ffffff' }); }
  if (tipo === 'burbujas' || tipo === 'gotas') brilloBorde(m, { color: op.colorBorde || '#dff6ff', fuerza: op.borde ?? 1.4, potencia: 2.6 });
  const im = new THREE.InstancedMesh(geo, m, n);
  im.frustumCulled = false;
  im.castShadow = tipo === 'confeti'; im.receiveShadow = false;
  const datos = Array.from({ length: n }, (_, i) => ({
    x: (rnd() - 0.5) * zx, y: (rnd() - 0.5) * zy, z: (rnd() - 0.5) * zz, f: rnd(), v: 0.6 + rnd() * 0.8, s: 0.5 + rnd(), a: rnd() * 6.283, b: rnd() * 6.283, c: cols[i % cols.length],
  }));
  const intens = op.intensidad ?? (tipo === 'motas' ? 3 : tipo === 'chispas' ? 8 : 1);
  datos.forEach((d, i) => im.setColorAt(i, tipo === 'motas' || tipo === 'chispas' ? d.c.clone().multiplyScalar(intens) : d.c));
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3(), dir = new THREE.Vector3(), y1 = new THREE.Vector3(0, 1, 0);
  const vel = op.velocidad ?? 1;
  im.pintar = (t, fuerza = 1) => {
    datos.forEach((d, i) => {
      let sc = tam * d.s * fuerza;
      if (tipo === 'motas') {
        p.set(c0.x + d.x + 0.25 * Math.sin(t * 0.3 * vel + d.a), c0.y + d.y + 0.2 * Math.sin(t * 0.23 * vel + d.b), c0.z + d.z + 0.2 * Math.cos(t * 0.27 * vel + d.a));
        sc *= 0.7 + 0.3 * Math.sin(t * 1.7 + d.b);
        q.identity(); s.set(sc, sc, sc);
      } else if (tipo === 'chispas') {
        const per = 0.9 / vel, u = (((t / per) + d.f) % 1 + 1) % 1, age = u * per;
        dir.set(Math.cos(d.a) * 1.6, 2.2 + d.v * 1.5, Math.sin(d.a) * 1.6).multiplyScalar(vel);
        p.set(c0.x + dir.x * age, c0.y + dir.y * age - 4.9 * age * age, c0.z + dir.z * age);
        const vy = dir.y - 9.8 * age;
        dir.set(dir.x, vy, dir.z).normalize();
        q.setFromUnitVectors(y1, dir);
        sc *= (1 - u);
        s.set(sc, sc * 9 * (1 - u * 0.5), sc);
      } else if (tipo === 'burbujas') {
        const u = (((t * 0.22 * vel * d.v) + d.f) % 1 + 1) % 1;
        p.set(c0.x + d.x + 0.05 * Math.sin(t * 3 + d.a), c0.y - zy / 2 + u * zy, c0.z + d.z + 0.04 * Math.cos(t * 2.4 + d.b));
        sc *= Math.sin(Math.PI * Math.min(1, u * 1.15));
        q.identity(); s.set(sc, sc, sc);
      } else if (tipo === 'gotas') {
        const u = (((t * 0.5 * vel * d.v) + d.f) % 1 + 1) % 1;
        p.set(c0.x + d.x, c0.y + zy / 2 - u * u * zy, c0.z + d.z);
        q.identity(); s.set(sc, sc * (1.2 + u * 1.5), sc);
      } else {
        const u = (((t * 0.18 * vel * d.v) + d.f) % 1 + 1) % 1;
        p.set(c0.x + d.x + 0.3 * Math.sin(t * 1.3 + d.a), c0.y + zy / 2 - u * zy, c0.z + d.z + 0.3 * Math.cos(t * 1.1 + d.b));
        e.set(t * 3 * d.v + d.a, t * 2.2 + d.b, t * 1.7 * d.v); q.setFromEuler(e);
        s.set(sc, sc, sc);
      }
      if (sc <= 1e-5) s.set(1e-5, 1e-5, 1e-5);
      m4.compose(p, q, s); im.setMatrixAt(i, m4);
    });
    im.instanceMatrix.needsUpdate = true;
  };
  return im;
}

// ---------------------------------------------------------------------------
//  Luces, suelo, fondo y entorno
// ---------------------------------------------------------------------------
function luzConSombra(intensidad, colorLuz, dir, area, mapa) {
  const l = new THREE.DirectionalLight(color(colorLuz), intensidad);
  l.position.copy(vec(dir));
  l.castShadow = true;
  l.shadow.mapSize.set(Q && Q.gpu ? Math.max(mapa, 2048) : mapa, Q && Q.gpu ? Math.max(mapa, 2048) : mapa);
  const s = l.shadow.camera;
  s.left = -area; s.right = area; s.top = area; s.bottom = -area; s.near = 0.1; s.far = 120;
  l.shadow.bias = -0.0004; l.shadow.normalBias = 0.025;
  l.shadow.radius = 4; l.shadow.blurSamples = 16;
  escena.add(l); escena.add(l.target);
  return l;
}
let rectIniciado = false;
function luzArea(colorLuz, intensidad, ancho, alto, pos, mira = [0, 1, 0]) {
  if (!rectIniciado) { RectAreaLightUniformsLib.init(); rectIniciado = true; }
  const l = new THREE.RectAreaLight(color(colorLuz), intensidad, ancho, alto);
  l.position.copy(vec(pos)); l.lookAt(vec(mira));
  escena.add(l);
  return l;
}
const luces = {
  estudio(op = {}) {
    const i = op.intensidad ?? 1;
    const hemi = new THREE.HemisphereLight(color(op.cielo || '#ffffff'), color(op.tierra || '#b9b3a8'), (op.ambiente ?? 0.9) * i);
    escena.add(hemi);
    const clave = luzConSombra(2.6 * i, op.color || '#fff6ea', op.direccion || [5, 9, 6], op.area ?? 6, op.mapa ?? 2048);
    const relleno = new THREE.DirectionalLight(color(op.colorRelleno || '#dfe9ff'), (op.relleno ?? 0.7) * i);
    relleno.position.set(-7, 4, 3); escena.add(relleno);
    const contra = new THREE.DirectionalLight(color(op.colorContra || '#ffffff'), (op.contra ?? 1.1) * i);
    contra.position.set(-2, 6, -9); escena.add(contra);
    return { hemi, clave, relleno, contra };
  },
  exterior(op = {}) {
    const i = op.intensidad ?? 1;
    const hemi = new THREE.HemisphereLight(color(op.cielo || '#cfe6ff'), color(op.tierra || '#8a7a5c'), (op.ambiente ?? 1.1) * i);
    escena.add(hemi);
    const sol = luzConSombra(3.0 * i, op.color || '#ffe7c4', op.direccion || [12, 18, 8], op.area ?? 14, op.mapa ?? 2048);
    return { hemi, sol };
  },
  // producto: caja de luz grande (suave) + dos recortes de color detrás + sombra suave al suelo.
  // Pensada para un protagonista en el origen de 1-3 m de alto.
  producto(op = {}) {
    const i = op.intensidad ?? 1, c = vec(op.centro || [0, 1, 0]);
    const hemi = new THREE.HemisphereLight(color(op.cielo || '#ffffff'), color(op.tierra || '#202020'), (op.ambiente ?? 0.25) * i);
    escena.add(hemi);
    const dir = op.direccion || [-3, 6, 4];
    const clave = luzArea(op.color || '#fff4e8', (op.fuerzaClave ?? 6) * i, op.anchoClave ?? 3, op.altoClave ?? 3, [c.x + dir[0], c.y + dir[1] * 0.6, c.z + dir[2]], c);
    const sombra = luzConSombra((op.fuerzaSombra ?? 1.2) * i, op.color || '#fff4e8', [dir[0] * 2, dir[1] * 2.2, dir[2] * 2], op.area ?? 4, op.mapa ?? 2048);
    sombra.target.position.copy(c);
    const [ci, cd] = op.recortes || ['#ff8a5c', '#5cc8ff'];
    const rIzq = luzArea(ci, (op.fuerzaRecorte ?? 14) * i, 0.6, 4, [c.x - 3.2, c.y + 0.6, c.z - 2.6], c);
    const rDer = luzArea(cd, (op.fuerzaRecorte ?? 14) * i, 0.6, 4, [c.x + 3.2, c.y + 0.6, c.z - 2.6], c);
    const tope = luzArea(op.colorTope || '#ffffff', (op.fuerzaTope ?? 3) * i, 2.5, 2.5, [c.x, c.y + 4, c.z + 0.5], c);
    return { hemi, clave, sombra, rIzq, rDer, tope };
  },
  // noche: luna fría con sombra + cielo azul muy tenue (las luces de verdad las pones tú: practica(), neon())
  noche(op = {}) {
    const i = op.intensidad ?? 1;
    const hemi = new THREE.HemisphereLight(color(op.cielo || '#3a4a8c'), color(op.tierra || '#120e18'), (op.ambiente ?? 0.6) * i);
    escena.add(hemi);
    const luna = luzConSombra((op.luna ?? 0.6) * i, op.colorLuna || '#9fb4ff', op.direccion || [-6, 12, -8], op.area ?? 12, op.mapa ?? 2048);
    return { hemi, luna };
  },
};
// practica(pos, {color, intensidad, distancia, bombilla, radio, sombra}) → luz real de la escena (bombilla, farola, lámpara)
function practica(pos, op = {}) {
  const c = op.color || '#ffc27a';
  const l = new THREE.PointLight(color(c), op.intensidad ?? 3, op.distancia ?? 4, op.caida ?? 2);
  l.position.copy(vec(pos));
  if (op.sombra) { l.castShadow = true; l.shadow.mapSize.set(512, 512); l.shadow.radius = 3; l.shadow.bias = -0.002; }
  escena.add(l);
  let b = null;
  if (op.bombilla !== false) {
    b = esfera(op.radio ?? 0.04, mat.luz(mezclaBlanco(c, 0.4), op.brillo ?? 8), 16);
    b.castShadow = false; b.receiveShadow = false;
    b.position.copy(l.position);
    escena.add(b);
  }
  return { luz: l, bombilla: b };
}

function suelo(op = {}) {
  const tam = op.tam ?? 200;
  const m = op.tipo === 'sombra'
    ? new THREE.ShadowMaterial({ opacity: op.opacidad ?? 0.25, color: color(op.colorSombra || '#000000') })
    : op.material || (op.mate === false
      ? new THREE.MeshStandardMaterial({ color: color(op.color || '#eeeeee'), roughness: op.rugosidad ?? 0.95, metalness: 0 })
      : new THREE.MeshLambertMaterial({ color: color(op.color || '#eeeeee') }));
  const s = new THREE.Mesh(new THREE.PlaneGeometry(tam, tam), m);
  s.rotation.x = -Math.PI / 2; s.position.y = op.y ?? 0;
  s.receiveShadow = true;
  escena.add(s);
  return s;
}
// sueloEspejo({color, reflejo, tam, y, resolucion, mascara}) → suelo brillante que refleja la escena
// (estudio de producto sobre negro, asfalto mojado con charcos: mascara = textura con los charcos)
function sueloEspejo(op = {}) {
  const tam = op.tam ?? 60, y = op.y ?? 0;
  const res = Q.gpu ? (op.resolucion ?? Q.reflejo) : Q.reflejo;
  const ref = new Reflector(new THREE.PlaneGeometry(tam, tam), { clipBias: 0.003, textureWidth: Math.round(W * res), textureHeight: Math.round(H * res), color: 0x7f7f7f, multisample: Q.gpu ? 4 : 0 });
  ref.rotation.x = -Math.PI / 2; ref.position.y = y; ref.userData.sinAO = true;   // la capa de encima ya cuenta para el AO
  escena.add(ref);
  const capaM = op.material || new THREE.MeshStandardMaterial({ color: color(op.color || '#101012'), roughness: op.rugosidad ?? 0.35, metalness: 0, transparent: true, opacity: 1 - (op.reflejo ?? 0.35), ...(op.mascara ? { alphaMap: op.mascara } : {}) });
  if (op.mascara && !op.material) capaM.opacity = 1;
  const capa = new THREE.Mesh(new THREE.PlaneGeometry(tam, tam), capaM);
  capa.rotation.x = -Math.PI / 2; capa.position.y = y + 0.002; capa.receiveShadow = true; capa.userData.conAO = true;
  escena.add(capa);
  return { reflector: ref, capa };
}
// sombraContacto(objeto | [x,y,z], {radio, opacidad, y, alto}) → sombra suave y oscura justo donde el objeto toca el suelo.
// Si le das un objeto, lo sigue sola y se aclara cuando el objeto sube.
let texContacto = null;
function sombraContacto(obj, op = {}) {
  texContacto = texContacto || textura2d(256, 256, (gg, w) => {
    const r = gg.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    r.addColorStop(0, 'rgba(0,0,0,1)'); r.addColorStop(0.35, 'rgba(0,0,0,0.6)'); r.addColorStop(0.7, 'rgba(0,0,0,0.15)'); r.addColorStop(1, 'rgba(0,0,0,0)');
    gg.fillStyle = r; gg.fillRect(0, 0, w, w);
  });
  const m = new THREE.MeshBasicMaterial({ map: texContacto, transparent: true, depthWrite: false, opacity: op.opacidad ?? 0.65, color: color(op.color || '#000000'), polygonOffset: true, polygonOffsetFactor: -4 });
  const s = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), m);
  s.rotation.x = -Math.PI / 2; s.renderOrder = 1;
  const y0 = op.y ?? 0.003, r = op.radio ?? 0.8;
  s.position.set(0, y0, 0); s.scale.set(r * 2, r * 2 * (op.alargar ?? 1), 1);
  escena.add(s);
  if (obj && obj.isObject3D) contactos.push({ s, obj, y0, r, alto: op.alto ?? 1.5, op: op.opacidad ?? 0.65, base: op.base ?? 0 });
  else if (obj) s.position.set(obj[0], y0, obj[2]);
  return s;
}
function actualizarContactos() {
  const p = new THREE.Vector3();
  contactos.forEach(c => {
    c.obj.getWorldPosition(p);
    const h = Math.max(0, p.y - c.base - c.y0);
    const k = limitar(h / c.alto);
    c.s.visible = c.obj.visible;
    c.s.position.set(p.x, c.y0, p.z);
    const esc = c.r * 2 * (1 + k * 0.8);
    c.s.scale.set(esc, esc, 1);
    c.s.material.opacity = c.op * (1 - k) * (1 - k);
  });
}

function fondo(c) {
  if (c && !Array.isArray(c) && typeof c === 'object' && !c.isColor) {
    // {tipo: 'radial', centro, borde, x, y} → degradado radial (foco de luz en el fondo)
    escena.background = textura2d(512, 512, (gg, w, h) => {
      const r = gg.createRadialGradient(w * (c.x ?? 0.5), h * (c.y ?? 0.45), 0, w * (c.x ?? 0.5), h * (c.y ?? 0.45), w * (c.radio ?? 0.75));
      r.addColorStop(0, c.centro); if (c.medio) r.addColorStop(0.45, c.medio); r.addColorStop(1, c.borde);
      gg.fillStyle = r; gg.fillRect(0, 0, w, h);
    });
  } else if (Array.isArray(c)) {
    escena.background = textura2d(16, 512, (gg, w, h) => {
      const gr = gg.createLinearGradient(0, 0, 0, h);
      c.forEach((cc, i) => gr.addColorStop(i / (c.length - 1), cc));
      gg.fillStyle = gr; gg.fillRect(0, 0, w, h);
    });
  } else {
    escena.background = color(c);
  }
}
function niebla(c, cerca = 20, lejos = 80) { escena.fog = new THREE.Fog(color(c), cerca, lejos); }

let pmrem = null, texturaEntorno = null;
function entorno(intensidad = 0.6) {
  if (!intensidad) { escena.environment = null; return; }
  if (!texturaEntorno) {
    pmrem = pmrem || new THREE.PMREMGenerator(renderer);
    texturaEntorno = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  }
  escena.environment = texturaEntorno;
  escena.environmentIntensity = intensidad;
}
// entornoEstudio({fondo, suelo, paneles:[{pos, tam:[w,h], color, fuerza}], intensidad})
// → reflejos de plató: cajas de luz y tiras que se ven reflejadas en metal, vidrio y plástico brillante.
function entornoEstudio(op = {}) {
  pmrem = pmrem || new THREE.PMREMGenerator(renderer);
  const e = new THREE.Scene();
  const cielo = new THREE.Mesh(new THREE.SphereGeometry(20, 32, 16), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false,
    uniforms: { arriba: { value: color(op.fondo || '#1a1c22') }, abajo: { value: color(op.suelo || '#060608') } },
    vertexShader: 'varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }',
    fragmentShader: 'uniform vec3 arriba; uniform vec3 abajo; varying vec3 vP; void main(){ gl_FragColor = vec4(mix(abajo, arriba, smoothstep(-0.25, 0.6, vP.y)), 1.); }',
  }));
  e.add(cielo);
  const paneles = op.paneles || [
    { pos: [0, 8, 2], tam: [8, 6], color: '#ffffff', fuerza: 3.2 },          // caja de luz cenital
    { pos: [-7, 2.5, 3], tam: [1.4, 9], color: '#fff3e6', fuerza: 5 },      // tira izquierda
    { pos: [7, 2.5, 1], tam: [1.4, 9], color: '#eaf4ff', fuerza: 5 },       // tira derecha
    { pos: [0, 2, -9], tam: [10, 3], color: '#ffffff', fuerza: 1.2 },       // fondo
    { pos: [4, 1, 7], tam: [3, 3], color: '#ffffff', fuerza: 1.5 },         // relleno frontal
  ];
  paneles.forEach(p => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(p.tam[0], p.tam[1]), new THREE.MeshBasicMaterial({ color: hdr(p.color || '#ffffff', p.fuerza ?? 3), side: THREE.DoubleSide }));
    m.position.copy(vec(p.pos)); m.lookAt(0, 1, 0);
    e.add(m);
  });
  const tx = pmrem.fromScene(e, op.suavidad ?? 0.02).texture;
  escena.environment = tx;
  escena.environmentIntensity = op.intensidad ?? 1;
  return tx;
}

// ---------------------------------------------------------------------------
//  POSTPROCESO (GPU)
// ---------------------------------------------------------------------------
const POST_BASE = {
  exposicion: 1, tonemap: 'aces',
  bloom: { fuerza: 0.35, radio: 0.55, umbral: 1.0 },
  ao: { fuerza: 1, radio: 0.35, grosor: 1.0 },
  dof: { apertura: 0.25, foco: null, max: 18 },
  maqueta: { fuerza: 0, foco: 0.5, ancho: 0.18 },
  movimiento: { muestras: 8, obturador: 0.5 },
  grano: 0.035, vineta: 0.28, aberracion: 0.8,
  grado: { contraste: 1.04, saturacion: 1.04, temperatura: 0, sombras: null, luces: null, mezcla: 0.12 },
};
function fusionar(a, b) {
  const r = Array.isArray(a) ? [...a] : { ...a };
  for (const k in (b || {})) {
    const v = b[k];
    r[k] = (v && typeof v === 'object' && !Array.isArray(v) && !v.isObject3D && !v.isVector3 && !v.isColor && a && typeof a[k] === 'object' && a[k] !== null) ? fusionar(a[k], v) : v;
  }
  return r;
}

let rt = {}, gtao = null, bloom = null, cuadAcum = null, cuadDof = null, cuadFinal = null, cuadCopia = null;
const VS = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }';

function prepararPost() {
  const opRT = { type: THREE.HalfFloatType, depthBuffer: false };
  const Wr = Math.round(W * Q.escala), Hr = Math.round(H * Q.escala);
  rt.escena = new THREE.WebGLRenderTarget(Wr, Hr, { type: THREE.HalfFloatType, samples: Q.msaa, depthTexture: new THREE.DepthTexture(Wr, Hr, THREE.UnsignedIntType) });
  rt.acum = new THREE.WebGLRenderTarget(Wr, Hr, opRT);
  rt.a = new THREE.WebGLRenderTarget(Wr, Hr, opRT);
  rt.b = new THREE.WebGLRenderTarget(Wr, Hr, opRT);

  cuadCopia = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: { t: { value: null }, peso: { value: 1 } }, vertexShader: VS, depthTest: false, depthWrite: false,
    fragmentShader: 'uniform sampler2D t; uniform float peso; varying vec2 vUv; void main(){ gl_FragColor = vec4(texture2D(t, vUv).rgb * peso, 1.); }',
  }));
  cuadAcum = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: { t: { value: null }, peso: { value: 1 } }, vertexShader: VS, depthTest: false, depthWrite: false, transparent: true,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
    fragmentShader: 'uniform sampler2D t; uniform float peso; varying vec2 vUv; void main(){ gl_FragColor = vec4(texture2D(t, vUv).rgb * peso, 1.); }',
  }));

  // Profundidad de campo con bokeh: «una sola pasada» por espiral de ángulo áureo
  // (técnica pública de Dennis Gustafsson, 2018), con efecto maqueta añadido.
  cuadDof = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: {
      tColor: { value: null }, tDepth: { value: null }, res: { value: new THREE.Vector2(Wr, Hr) },
      cerca: { value: 0.05 }, lejos: { value: 600 }, foco: { value: 5 }, apertura: { value: 0.25 },
      maxBlur: { value: 18 }, paso: { value: 0.5 }, escala: { value: Hr / 1080 },
      mqFuerza: { value: 0 }, mqFoco: { value: 0.5 }, mqAncho: { value: 0.18 },
    },
    vertexShader: VS, depthTest: false, depthWrite: false,
    fragmentShader: `
      #include <packing>
      uniform sampler2D tColor; uniform sampler2D tDepth; uniform vec2 res;
      uniform float cerca, lejos, foco, apertura, maxBlur, paso, escala, mqFuerza, mqFoco, mqAncho;
      varying vec2 vUv;
      const float GA = 2.39996323;
      float prof(vec2 uv) { return -perspectiveDepthToViewZ(texture2D(tDepth, uv).x, cerca, lejos); }
      float coc(float z, vec2 uv) {
        float c = apertura * 42.0 * escala * abs(1.0 - foco / max(z, 0.001));
        float m = mqFuerza * maxBlur * escala * smoothstep(mqAncho, mqAncho + 0.32, abs(uv.y - mqFoco));
        return min(max(c, m), maxBlur * escala);
      }
      void main() {
        float zc = prof(vUv);
        float cc = coc(zc, vUv);
        vec3 col = texture2D(tColor, vUv).rgb;
        float tot = 1.0;
        float mb = maxBlur * escala;
        if (mb < 0.5) { gl_FragColor = vec4(col, 1.); return; }
        float r = paso;
        float ang = 0.0;
        for (int i = 0; i < 900; i++) {
          if (r >= mb) break;
          vec2 tc = vUv + vec2(cos(ang), sin(ang)) * r / res;
          vec3 sc = texture2D(tColor, tc).rgb;
          float zs = prof(tc);
          float cs = coc(zs, tc);
          if (zs > zc) cs = clamp(cs, 0.0, cc * 2.0);
          float m = smoothstep(r - 0.5, r + 0.5, cs);
          col += mix(col / tot, sc, m);
          tot += 1.0;
          r += paso / r;
          ang += GA;
        }
        gl_FragColor = vec4(col / tot, 1.);
      }`,
  }));

  // Pase final: exposición, aberración, tone mapping, gradación, viñeta y grano
  cuadFinal = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: {
      t: { value: null }, res: { value: new THREE.Vector2(W, H) }, exposicion: { value: 1 }, modo: { value: 1 },
      grano: { value: 0.035 }, semilla: { value: 0 }, vineta: { value: 0.28 }, aberracion: { value: 0.8 },
      contraste: { value: 1.04 }, saturacion: { value: 1.04 }, temperatura: { value: 0 },
      tSombras: { value: new THREE.Vector3(0, 0, 0) }, tLuces: { value: new THREE.Vector3(0, 0, 0) },
    },
    vertexShader: VS, depthTest: false, depthWrite: false,
    fragmentShader: `
      uniform sampler2D t; uniform vec2 res; uniform float exposicion, grano, semilla, vineta, aberracion, contraste, saturacion, temperatura;
      uniform int modo; uniform vec3 tSombras, tLuces;
      varying vec2 vUv;
      // ACES (ajuste de three.js r170) · AgX (Filament / three.js r170) · Neutro (Khronos PBR Neutral)
      vec3 RRTAndODTFit(vec3 v){ vec3 a = v*(v+0.0245786)-0.000090537; vec3 b = v*(0.983729*v+0.4329510)+0.238081; return a/b; }
      vec3 aces(vec3 c){
        const mat3 I = mat3(vec3(0.59719,0.07600,0.02840), vec3(0.35458,0.90834,0.13383), vec3(0.04823,0.01566,0.83777));
        const mat3 O = mat3(vec3(1.60475,-0.10208,-0.00327), vec3(-0.53108,1.10813,-0.07276), vec3(-0.07367,-0.00605,1.07602));
        c = c / 0.6; c = I * c; c = RRTAndODTFit(c); c = O * c; return clamp(c, 0., 1.);
      }
      vec3 agxC(vec3 x){ vec3 x2=x*x; vec3 x4=x2*x2; return 15.5*x4*x2 - 40.14*x4*x + 31.96*x4 - 6.868*x2*x + 0.4298*x2 + 0.1191*x - 0.00232; }
      vec3 agx(vec3 c){
        const mat3 A = mat3(vec3(0.6274,0.0691,0.0164), vec3(0.3293,0.9195,0.0880), vec3(0.0433,0.0113,0.8956));
        const mat3 B = mat3(vec3(1.6605,-0.1246,-0.0182), vec3(-0.5876,1.1329,-0.1006), vec3(-0.0728,-0.0083,1.1187));
        const mat3 In = mat3(vec3(0.856627153315983,0.137318972929847,0.11189821299995), vec3(0.0951212405381588,0.761241990602591,0.0767994186031903), vec3(0.0482516061458583,0.101439036467562,0.811302368396859));
        const mat3 Out = mat3(vec3(1.1271005818144368,-0.1413297634984383,-0.14132976349843826), vec3(-0.11060664309660323,1.157823702216272,-0.11060664309660294), vec3(-0.016493938717834573,-0.016493938717834257,1.2519364065950405));
        c = A * c; c = In * c; c = max(c, 1e-10); c = log2(c); c = (c + 12.47393) / 16.500; c = clamp(c, 0., 1.);
        c = agxC(c); c = Out * c; c = pow(max(vec3(0.), c), vec3(2.2)); c = B * c; return clamp(c, 0., 1.);
      }
      vec3 neutro(vec3 c){
        const float S = 0.76; const float D = 0.15;
        float x = min(c.r, min(c.g, c.b)); float off = x < 0.08 ? x - 6.25*x*x : 0.04; c -= off;
        float pk = max(c.r, max(c.g, c.b)); if (pk < S) return c;
        float d = 1. - S; float np = 1. - d*d/(pk + d - S); c *= np/pk;
        float gg = 1. - 1./(D*(pk - np) + 1.); return mix(c, vec3(np), gg);
      }
      vec3 aSRGB(vec3 c){ return mix(c*12.92, 1.055*pow(c, vec3(1./2.4)) - 0.055, step(0.0031308, c)); }
      float hash(vec2 p){ p = fract(p*vec2(443.897, 441.423)); p += dot(p, p.yx + 19.19); return fract((p.x + p.y)*p.x); }
      void main(){
        vec2 d = vUv - 0.5;
        float r2 = dot(d*vec2(res.x/res.y, 1.), d*vec2(res.x/res.y, 1.));
        vec2 off = d * aberracion * r2 * 2.2 / res * (res.y/1080.0) * 1.0;
        vec3 c;
        c.r = texture2D(t, vUv - off).r; c.g = texture2D(t, vUv).g; c.b = texture2D(t, vUv + off).b;
        c *= exposicion;
        c *= vec3(1.0 + temperatura*0.08, 1.0, 1.0 - temperatura*0.08);
        if (modo == 1) c = aces(c); else if (modo == 2) c = agx(c); else if (modo == 3) c = clamp(neutro(c), 0., 1.); else c = clamp(c, 0., 1.);
        c = aSRGB(c);
        float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
        c = mix(vec3(l), c, saturacion);
        c = (c - 0.5) * contraste + 0.5;
        c += tSombras * (1.0 - smoothstep(0.0, 0.6, l)) + tLuces * smoothstep(0.4, 1.0, l);
        float v = smoothstep(0.25, 1.25, length(d * vec2(1.0, res.y/res.x) * 1.9));
        c *= 1.0 - vineta * v;
        float n = hash(gl_FragCoord.xy + semilla * 17.13) + hash(gl_FragCoord.xy * 1.37 + semilla * 3.1) - 1.0;
        c += n * grano * (0.6 + 0.4 * (1.0 - abs(l - 0.5) * 2.0));
        gl_FragColor = vec4(clamp(c, 0., 1.), 1.);
      }`,
  }));

  if (Q.ao) {
    const mr = Math.random, r = azar(1234); Math.random = r;     // ruido del GTAO repetible
    gtao = new GTAOPass(escena, camara, Wr, Hr);
    Math.random = mr;
    gtao.output = GTAOPass.OUTPUT.Default;
    // El AO no debe «ver» suelos enormes (en ángulo rasante dejan rectángulos oscuros) ni lo
    // transparente (vidrio, gotas, burbujas, sombras de contacto): esos no ocluyen.
    const ocultarBase = gtao.overrideVisibility.bind(gtao);
    gtao.overrideVisibility = function () {
      ocultarBase();
      this.scene.traverse(o => {
        if (o.isSprite) { o.visible = false; return; }   // los Sprite saldrían como cuadros negros
        if (!o.isMesh) return;
        const m = Array.isArray(o.material) ? o.material[0] : o.material;
        if (o.userData.sinAO || (!o.userData.conAO && m && (m.transparent || m.transmission > 0 || m.isShadowMaterial))) o.visible = false;
      });
    };
  }
  bloom = new UnrealBloomPass(new THREE.Vector2(Q.gpu ? Wr : Wr / 2, Q.gpu ? Hr : Hr / 2), 0.35, 0.55, 1.0);
}

function pase(cuad, destino) { renderer.setRenderTarget(destino); cuad.render(renderer); }

function distanciaFoco() {
  const f = P.dof.foco ?? camInfo.foco;
  const enVista = v => -v.clone().applyMatrix4(camara.matrixWorldInverse).z;
  if (f === null || f === undefined) return camInfo.mira ? enVista(camInfo.mira) : 6;
  if (typeof f === 'number') return f;
  if (f.isObject3D) return enVista(f.getWorldPosition(new THREE.Vector3()));
  return enVista(vec(f));
}

function dibujar3d(t) {
  const N = Math.max(1, Math.round(Q.subfotogramas ? (P.movimiento.muestras || 1) : 1));
  const obt = P.movimiento.obturador ?? 0.5;
  // orden: el último subfotograma es el más cercano a t (su profundidad y su AO son los que se usan)
  const offs = [];
  for (let i = 0; i < N; i++) offs.push(N === 1 ? 0 : ((i + 0.5) / N - 0.5) * obt / FPS);
  offs.sort((a, b) => Math.abs(b) - Math.abs(a));
  renderer.autoClear = true;
  for (let i = 0; i < N; i++) {
    pintarEscena(t + offs[i]);
    actualizarContactos();
    escena.updateMatrixWorld(true);
    renderer.setRenderTarget(rt.escena);
    renderer.clear();
    renderer.render(escena, camara);
    if (N > 1) {
      if (i === 0) { cuadCopia.material.uniforms.t.value = rt.escena.texture; cuadCopia.material.uniforms.peso.value = 1 / N; pase(cuadCopia, rt.acum); }
      else { cuadAcum.material.uniforms.t.value = rt.escena.texture; cuadAcum.material.uniforms.peso.value = 1 / N; renderer.setRenderTarget(rt.acum); renderer.autoClear = false; cuadAcum.render(renderer); renderer.autoClear = true; }
    }
  }
  let src = N > 1 ? rt.acum : rt.escena;
  const libre = () => (src === rt.a ? rt.b : rt.a);
  // oclusión ambiental (contacto y rincones oscuros)
  if (Q.ao && gtao && P.ao.fuerza > 0) {
    gtao.updateGtaoMaterial({ radius: P.ao.radio, thickness: P.ao.grosor, distanceExponent: 1, scale: 1 });
    gtao.blendIntensity = P.ao.fuerza;
    gtao.output = P.ao.ver ? GTAOPass.OUTPUT[P.ao.ver] : GTAOPass.OUTPUT.Default;   // depuración: 'AO', 'Denoise', 'Depth', 'Normal'
    const dst = libre();
    // con overrideMaterial, three.js pintaría el plano del FONDO (2×2 en el origen) en el búfer del AO:
    // sale un rectángulo negro. Se quita el fondo solo durante este pase.
    const fondoGuardado = escena.background; escena.background = null;
    gtao.render(renderer, dst, src);
    escena.background = fondoGuardado;
    src = dst;
  }
  // profundidad de campo + efecto maqueta
  const ap = camInfo.apertura ?? P.dof.apertura;
  const mq = Q.gpu ? P.maqueta.fuerza : 0;      // en CPU el efecto maqueta va por la capa 2D
  if ((ap > 0 || mq > 0) && P.dof.max > 0) {
    const u = cuadDof.material.uniforms;
    u.tColor.value = src.texture; u.tDepth.value = rt.escena.depthTexture;
    u.cerca.value = camara.near; u.lejos.value = camara.far;
    u.foco.value = distanciaFoco(); u.apertura.value = ap; u.maxBlur.value = P.dof.max; u.paso.value = Q.pasoDof;
    u.mqFuerza.value = mq; u.mqFoco.value = P.maqueta.foco; u.mqAncho.value = P.maqueta.ancho;
    const dst = libre();
    pase(cuadDof, dst);
    src = dst;
  }
  // resplandor (bloom): lo que pasa de «umbral» irradia
  if (P.bloom.fuerza > 0 && Q.gpu) {             // en CPU el resplandor va por la capa 2D
    if (src === rt.escena) { cuadCopia.material.uniforms.t.value = src.texture; cuadCopia.material.uniforms.peso.value = 1; pase(cuadCopia, rt.a); src = rt.a; }
    bloom.strength = P.bloom.fuerza; bloom.radius = P.bloom.radio; bloom.threshold = P.bloom.umbral;
    bloom.render(renderer, null, src);
  }
  const f = cuadFinal.material.uniforms, G = P.grado;
  f.t.value = src.texture; f.exposicion.value = P.exposicion;
  f.modo.value = { aces: 1, agx: 2, neutro: 3, ninguno: 0 }[P.tonemap] ?? 1;
  f.grano.value = P.grano; f.semilla.value = Math.round(t * FPS) % 997; f.vineta.value = P.vineta; f.aberracion.value = P.aberracion;
  f.contraste.value = G.contraste; f.saturacion.value = G.saturacion; f.temperatura.value = G.temperatura;
  const tinte = (c, k) => { if (!c) return new THREE.Vector3(0, 0, 0); const k2 = color(c); const l = 0.2126 * k2.r + 0.7152 * k2.g + 0.0722 * k2.b; return new THREE.Vector3((k2.r - l) * k, (k2.g - l) * k, (k2.b - l) * k); };
  f.tSombras.value = tinte(G.sombras, G.mezcla ?? 0.12); f.tLuces.value = tinte(G.luces, G.mezcla ?? 0.12);
  renderer.setRenderTarget(null);
  cuadFinal.render(renderer);
  if (N > 1) pintarEscena(t);     // deja la escena en t para la capa 2D (rótulos que siguen a piezas)
}

// API para la escena: ctx.post
const post = {
  ajustar(op) { P = fusionar(P, op); return post; },
  get valores() { return P; },
  foco(f) { P.dof.foco = f; return post; },             // objeto, [x,y,z] o distancia; null = lo que mira la cámara
  apertura(a) { P.dof.apertura = a; return post; },
  // compatibilidad con escenas de la versión 1
  maqueta(op = {}) {
    P.maqueta = { fuerza: op.fuerza ?? 1, foco: op.foco ?? 0.5, ancho: op.ancho ?? 0.18 };
    return { foco(f) { P.maqueta.foco = f; }, fuerza(k) { P.maqueta.fuerza = k; }, ancho(a) { P.maqueta.ancho = a; } };
  },
  brillo(op = {}) {
    P.bloom.fuerza = (op.fuerza ?? 0.45) * 1.3; P.bloom.radio = limitar((op.radio ?? 7) / 12, 0.1, 1);
    if (op.umbral !== undefined) P.bloom.umbral = op.umbral;
    return { fuerza(k) { P.bloom.fuerza = k * 1.3; }, radio(r) { P.bloom.radio = limitar(r / 12, 0.1, 1); } };
  },
};

// ---------------------------------------------------------------------------
//  Capa 2D encima: rótulos, títulos y cifras (tipografía Inter)
// ---------------------------------------------------------------------------
const u = () => Math.min(W, H) / 1080;
const ACENTO = '#ff5a36';

function puntoPantalla(en, desplaza) {
  const v = en && en.isObject3D ? en.getWorldPosition(new THREE.Vector3()) : vec(en);
  if (desplaza) v.add(vec(desplaza));
  const p = v.project(camara);
  return { x: (p.x + 1) / 2 * W, y: (1 - p.y) / 2 * H, detras: p.z > 1 };
}

function rotulo(op) {
  const r = { ...op, p: 0, mostrar(p) { r.p = limitar(p); return r; } };
  rotulos.push(r);
  return r;
}
function titulo(op) {
  const T = { ...op, p: 0, mostrar(p) { T.p = limitar(p); return T; } };
  titulos.push(T);
  return T;
}
function cifra(op) {
  const C = { ...op, p: 0, valor: 0, mostrar(p, valor) { C.p = limitar(p); if (valor !== undefined) C.valor = valor; return C; } };
  cifras.push(C);
  return C;
}
const numero = (v, dec = 0) => Number(v).toLocaleString('es-ES', { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: 'always' });

function cajaRedonda(x, y, w, h, r) { g.beginPath(); g.roundRect(x, y, w, h, r); }

// Rótulo FINO (por defecto): punto de anclaje · línea guía fina con codo · círculo numerado de trazo ·
// texto en versalitas con espaciado que se escribe letra a letra · subtítulo fino debajo.
function pintarRotuloFino(r, a) {
  const k = u(), oscuro = r.tema === 'oscuro', acento = r.acento || (oscuro ? '#ffd27a' : ACENTO);
  const tinta = r.color || (oscuro ? 'rgba(255,255,255,0.96)' : 'rgba(18,18,22,0.92)');
  const pPunto = ease.rebote(limitar(r.p / 0.25));
  const pLinea = ease.suave(limitar((r.p - 0.08) / 0.42));
  const pCirc = ease.salida(limitar((r.p - 0.32) / 0.3));
  const pTexto = limitar((r.p - 0.42) / 0.5);
  const dist = (r.dist ?? 150) * k, lado = r.lado || 'derecha';
  const tam = (r.tam ?? 28) * k, tamS = tam * 0.72;
  const txt = String(r.texto).toUpperCase();
  g.save();
  g.font = `500 ${tam}px Inter`; g.letterSpacing = `${tam * 0.16}px`;
  const wT = g.measureText(txt).width;
  g.font = `400 ${tamS}px Inter`; g.letterSpacing = `${tamS * 0.02}px`;
  const wS = r.sub ? g.measureText(r.sub).width : 0;
  const circ = r.num !== undefined ? tam * 0.74 : 0;
  const hueco = circ ? circ * 2 + 12 * k : 0;
  const ancho = hueco + Math.max(wT, wS);
  let bx, by, dir;
  if (r.fijo) { bx = r.fijo[0] * W; by = r.fijo[1] * H; dir = bx >= a.x ? 1 : -1; }
  else {
    dir = lado === 'izquierda' ? -1 : 1;
    const sube = lado === 'arriba' ? -1 : lado === 'abajo' ? 1 : -0.45;
    bx = a.x + dir * dist * (lado === 'arriba' || lado === 'abajo' ? 0.55 : 1);
    by = a.y + sube * dist * 0.62;
  }
  // codo: diagonal desde la pieza y tramo horizontal hasta el texto
  const codoX = bx - dir * Math.min(46 * k, Math.abs(bx - a.x) * 0.4), codoY = by;
  const largo1 = Math.hypot(codoX - a.x, codoY - a.y), largo2 = Math.abs(bx - codoX), tot = largo1 + largo2;
  const hecho = pLinea * tot;
  g.strokeStyle = tinta; g.lineWidth = 1.6 * k; g.lineCap = 'round';
  if (r.sombra !== false) { g.shadowColor = oscuro ? 'rgba(0,0,0,0.55)' : 'rgba(255,255,255,0.35)'; g.shadowBlur = 6 * k; }
  g.beginPath(); g.moveTo(a.x, a.y);
  if (hecho <= largo1) g.lineTo(a.x + (codoX - a.x) * hecho / largo1, a.y + (codoY - a.y) * hecho / largo1);
  else { g.lineTo(codoX, codoY); g.lineTo(codoX + (bx - codoX) * (hecho - largo1) / Math.max(1, largo2), codoY); }
  if (pLinea > 0) g.stroke();
  // anclaje: punto lleno + anillo
  g.fillStyle = acento;
  g.beginPath(); g.arc(a.x, a.y, 4.5 * k * pPunto, 0, Math.PI * 2); g.fill();
  g.strokeStyle = acento; g.lineWidth = 1.4 * k; g.globalAlpha = 0.55 * pPunto;
  g.beginPath(); g.arc(a.x, a.y, 10 * k * pPunto, 0, Math.PI * 2); g.stroke();
  g.globalAlpha = 1;
  // bloque de texto (a la derecha o a la izquierda del final de la línea)
  const x0 = dir > 0 ? bx + 10 * k : bx - 10 * k - ancho;
  let tx = x0;
  if (circ && pCirc > 0) {
    const cx = x0 + circ + 1 * k, cy = by;
    g.strokeStyle = acento; g.lineWidth = 1.5 * k;
    g.beginPath(); g.arc(cx, cy, circ, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * pCirc); g.stroke();
    g.globalAlpha = pCirc; g.fillStyle = acento; g.font = `500 ${tam * 0.82}px Inter`; g.letterSpacing = '0px';
    g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(String(r.num), cx, cy + 1 * k);
    g.globalAlpha = 1;
    tx = x0 + hueco;
  }
  g.textAlign = 'left'; g.textBaseline = 'middle';
  if (pTexto > 0) {
    const n = Math.ceil(txt.length * Math.min(1, pTexto * 1.35));
    g.font = `500 ${tam}px Inter`; g.letterSpacing = `${tam * 0.16}px`; g.fillStyle = tinta;
    g.fillText(txt.slice(0, n), tx, by - (r.sub ? tamS * 0.62 : 0));
    if (r.sub) {
      const ps = limitar((pTexto - 0.35) / 0.65);
      g.globalAlpha = ps * 0.78; g.font = `400 ${tamS}px Inter`; g.letterSpacing = `${tamS * 0.02}px`;
      g.fillText(r.sub, tx, by + tam * 0.62 + (1 - ps) * 6 * k);
      g.globalAlpha = 1;
    }
  }
  g.letterSpacing = '0px';
  g.restore();
}

function pintarRotulo(r) {
  if (r.p <= 0) return;
  const a = puntoPantalla(r.en, r.desplaza);
  if (a.detras) return;
  if ((r.estilo || 'fino') === 'fino') { pintarRotuloFino(r, a); return; }
  // estilo «caja» (versión 1)
  const k = u();
  const oscuro = r.tema === 'oscuro';
  const acento = r.acento || ACENTO;
  const pPunto = ease.rebote(limitar(r.p / 0.3));
  const pLinea = ease.salida(limitar((r.p - 0.12) / 0.4));
  const pCaja = ease.salida(limitar((r.p - 0.35) / 0.65));
  const dist = (r.dist ?? 170) * k;
  let bx, by;
  if (r.fijo) { bx = r.fijo[0] * W; by = r.fijo[1] * H; }
  else {
    const lado = r.lado || 'derecha';
    bx = a.x + (lado === 'derecha' ? dist : lado === 'izquierda' ? -dist : 0);
    by = a.y + (lado === 'arriba' ? -dist * 0.8 : lado === 'abajo' ? dist * 0.8 : -dist * 0.42);
  }
  const fT = 700, tamT = (r.tam ?? 30) * k, tamS = tamT * 0.72;
  g.font = `${fT} ${tamT}px Inter`;
  const wT = g.measureText(r.texto).width;
  g.font = `500 ${tamS}px Inter`;
  const wS = r.sub ? g.measureText(r.sub).width : 0;
  const pad = 16 * k, circ = r.num !== undefined ? tamT * 1.25 : 0;
  const ancho = pad * 2 + (circ ? circ + 12 * k : 0) + Math.max(wT, wS);
  const alto = pad * 2 + tamT * 1.1 + (r.sub ? tamS * 1.3 : 0);
  const izq = bx < a.x - 1 ? bx - ancho : (Math.abs(bx - a.x) <= 1 ? bx - ancho / 2 : bx);
  const arriba = by - alto / 2;
  const fx = Math.abs(bx - a.x) <= 1 ? bx : (bx < a.x ? izq + ancho : izq);
  const fy = Math.abs(bx - a.x) <= 1 ? (by < a.y ? arriba + alto : arriba) : by;
  g.save();
  g.strokeStyle = oscuro ? 'rgba(255,255,255,0.9)' : 'rgba(20,20,24,0.85)';
  g.lineWidth = 2.5 * k;
  g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(a.x + (fx - a.x) * pLinea, a.y + (fy - a.y) * pLinea); g.stroke();
  g.fillStyle = acento;
  g.beginPath(); g.arc(a.x, a.y, 8 * k * pPunto, 0, Math.PI * 2); g.fill();
  g.strokeStyle = '#ffffff'; g.lineWidth = 3 * k * pPunto; g.stroke();
  if (pCaja > 0) {
    g.globalAlpha = pCaja;
    const dy = (1 - pCaja) * 14 * k;
    g.shadowColor = 'rgba(0,0,0,0.22)'; g.shadowBlur = 22 * k; g.shadowOffsetY = 8 * k;
    g.fillStyle = oscuro ? 'rgba(18,18,22,0.92)' : 'rgba(255,255,255,0.96)';
    cajaRedonda(izq, arriba + dy, ancho, alto, 14 * k); g.fill();
    g.shadowColor = 'transparent';
    let tx = izq + pad;
    if (circ) {
      g.fillStyle = acento;
      g.beginPath(); g.arc(tx + circ / 2, arriba + dy + alto / 2, circ / 2, 0, Math.PI * 2); g.fill();
      g.fillStyle = '#ffffff'; g.font = `800 ${tamT * 0.78}px Inter`; g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText(String(r.num), tx + circ / 2, arriba + dy + alto / 2 + 1 * k);
      tx += circ + 12 * k;
    }
    g.textAlign = 'left'; g.textBaseline = 'alphabetic';
    g.fillStyle = oscuro ? '#ffffff' : '#141418';
    g.font = `${fT} ${tamT}px Inter`;
    const base1 = arriba + dy + pad + tamT * 0.88;
    g.fillText(r.texto, tx, base1);
    if (r.sub) {
      g.fillStyle = oscuro ? 'rgba(255,255,255,0.7)' : '#5d5f66';
      g.font = `500 ${tamS}px Inter`;
      g.fillText(r.sub, tx, base1 + tamS * 1.3);
    }
  }
  g.restore();
}

// Título. efecto: 'letras' (cada letra entra con desenfoque y sube; por defecto) · 'linea' (versión 1) ·
// 'tracking' (las letras se juntan desde muy separadas). etiqueta = versalitas de color encima.
function pintarTitulo(T) {
  if (T.p <= 0) return;
  const k = u();
  const lineas = String(T.texto).split('\n');
  const tam = (T.tam ?? 76) * k, alto = tam * 1.06;
  const pos = T.pos || 'arriba-izquierda';
  const centrado = pos === 'arriba' || pos === 'abajo' || pos === 'centro';
  const margen = (T.margen ?? 96) * k;
  const bloque = lineas.length * alto + (T.sub ? tam * 0.62 : 0) + (T.etiqueta ? tam * 0.62 : 0);
  let x = centrado ? W / 2 : margen;
  let y = pos.startsWith('arriba') ? margen * 0.9 : pos === 'centro' ? (H - bloque) / 2 : H - margen * 0.9 - bloque;
  if (T.y !== undefined) y = T.y * H;
  if (T.x !== undefined) x = T.x * W;
  const efecto = T.efecto || 'letras';
  const sombra = () => { if (T.sombra) { g.shadowColor = 'rgba(0,0,0,0.35)'; g.shadowBlur = 18 * k; g.shadowOffsetY = 4 * k; } };
  g.save();
  g.textAlign = 'left';
  g.textBaseline = 'alphabetic';
  if (T.etiqueta) {
    const pe = ease.salida(limitar(T.p / 0.4));
    const te = tam * 0.24, sp = te * 0.28;
    g.font = `600 ${te}px Inter`; g.letterSpacing = `${sp}px`;
    const et = T.etiqueta.toUpperCase();
    const we = g.measureText(et).width;
    const ex = centrado ? x - we / 2 : x;
    g.globalAlpha = pe;
    if ((T.estiloEtiqueta || 'texto') === 'pastilla') {
      g.font = `800 ${tam * 0.3}px Inter`; g.letterSpacing = `${tam * 0.04}px`;
      const wp = g.measureText(et).width + tam * 0.36, px = centrado ? x - wp / 2 : x;
      g.fillStyle = T.colorEtiqueta || ACENTO; cajaRedonda(px, y, wp, tam * 0.5, tam * 0.25); g.fill();
      g.fillStyle = '#ffffff'; g.fillText(et, px + tam * 0.18, y + tam * 0.36);
    } else {
      g.fillStyle = T.colorEtiqueta || ACENTO;
      const lx = centrado ? ex : x;
      if (!centrado) { g.fillRect(lx, y + te * 0.55, tam * 0.36 * pe, Math.max(1.5, 2 * k)); }
      g.fillText(et, centrado ? ex : lx + tam * 0.5, y + te * 0.9);
    }
    g.letterSpacing = '0px';
    y += tam * 0.62;
    g.globalAlpha = 1;
  }
  g.font = `${T.peso ?? 800} ${tam}px ${T.fuente || 'Inter'}`;
  const esp = T.espaciado ?? -0.025;
  lineas.forEach((ln, i) => {
    const yb = y + (i + 1) * alto - tam * 0.2;
    if (efecto === 'linea') {
      const pl = ease.salidaFuerte(limitar((T.p - i * 0.12) / 0.55));
      if (pl <= 0) return;
      g.save();
      g.letterSpacing = `${tam * esp}px`;
      g.beginPath(); g.rect(0, y + i * alto - tam * 0.1, W, alto + tam * 0.12); g.clip();
      g.globalAlpha = Math.min(1, pl * 1.5); sombra();
      g.fillStyle = T.color || '#111114';
      g.textAlign = centrado ? 'center' : 'left';
      g.fillText(ln, x, yb + (1 - pl) * alto);
      g.restore();
      return;
    }
    // por letras: medir cada letra con el espaciado final
    const chars = [...ln];
    const anchos = chars.map(ch => g.measureText(ch).width + tam * esp);
    const total = anchos.reduce((s, v) => s + v, 0) - tam * esp;
    let cx = centrado ? x - total / 2 : x;
    const nL = chars.length;
    chars.forEach((ch, j) => {
      const ord = i * 0.15 + (j / Math.max(1, nL)) * 0.35;
      const pl = limitar((T.p - ord) / 0.5);
      const e = ease.salidaFuerte(pl);
      if (pl > 0 && ch.trim()) {
        g.save();
        g.globalAlpha = Math.min(1, pl * 1.8);
        const borroso = (1 - e) * 14 * k;
        if (borroso > 0.3) g.filter = `blur(${borroso.toFixed(1)}px)`;
        sombra();
        g.fillStyle = T.color || '#111114';
        let dx = 0;
        if (efecto === 'tracking') dx = (j - nL / 2) * tam * 0.35 * (1 - e);
        g.fillText(ch, cx + dx, yb + (efecto === 'tracking' ? 0 : (1 - e) * tam * 0.45));
        g.restore();
      }
      cx += anchos[j];
    });
  });
  if (T.sub) {
    const ps = ease.salida(limitar((T.p - 0.4) / 0.5));
    g.globalAlpha = ps;
    g.font = `${T.pesoSub ?? 400} ${tam * 0.3}px Inter`;
    g.letterSpacing = `${tam * 0.3 * (T.espaciadoSub ?? 0.01)}px`;
    g.textAlign = centrado ? 'center' : 'left';
    sombra();
    g.fillStyle = T.colorSub || 'rgba(20,20,24,0.68)';
    g.fillText(T.sub, x, y + lineas.length * alto + tam * 0.42 + (1 - ps) * 10 * k);
    g.letterSpacing = '0px';
  }
  g.restore();
}

function pintarCifra(C) {
  if (C.p <= 0) return;
  const k = u();
  const a = C.en ? puntoPantalla(C.en, C.desplaza) : { x: (C.x ?? 0.5) * W, y: (C.y ?? 0.5) * H };
  if (a.detras) return;
  const tam = (C.tam ?? 64) * k;
  const pe = ease.rebote(limitar(C.p));
  g.save();
  g.globalAlpha = limitar(C.p * 2);
  g.translate(a.x, a.y);
  g.scale(0.6 + 0.4 * pe, 0.6 + 0.4 * pe);
  g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  g.font = `800 ${tam}px Inter`;
  g.letterSpacing = `${-tam * 0.02}px`;
  if (C.sombra !== false) { g.shadowColor = 'rgba(0,0,0,0.28)'; g.shadowBlur = 16 * k; g.shadowOffsetY = 5 * k; }
  g.fillStyle = C.color || '#111114';
  g.fillText(`${C.prefijo || ''}${numero(C.valor, C.decimales || 0)}${C.sufijo || ''}`, 0, 0);
  if (C.pie) {
    g.letterSpacing = `${tam * 0.34 * 0.12}px`;
    g.font = `500 ${tam * 0.3}px Inter`;
    g.fillStyle = C.colorPie || C.color || '#111114';
    g.globalAlpha = limitar(C.p * 2) * 0.8;
    g.fillText(C.pie.toUpperCase(), 0, tam * 0.55);
  }
  g.restore();
}

// ---------------------------------------------------------------------------
//  Primitivas Explicador Tech / Dual (plató oscuro ↔ crema editorial)
//  Todas 100 % deterministas (seek-safe) y GPU-friendly.
// ---------------------------------------------------------------------------

// rejillaTech({tam, paso, color, fondo, opacidad, glow, y}) → suelo tech en perspectiva anti-aliased
function rejillaTech(op = {}) {
  const tam = op.tam ?? 46;
  const U = {
    uColor: { value: color(op.color || '#6d4aff') },
    uFondo: { value: color(op.fondo || '#0c0918') },
    uGlow: { value: color(op.glow || op.color || '#7c3aed') },
    uPaso: { value: op.paso ?? 0.85 },
    uOpacidad: { value: op.opacidad ?? 0.72 },
    uRadio: { value: op.radio ?? 20.0 },
    uGlowFuerza: { value: op.glowFuerza ?? 0.24 },
  };
  const m = new THREE.ShaderMaterial({
    uniforms: U,
    transparent: true,
    depthWrite: false,
    vertexShader: `
      varying vec3 vMundo;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vMundo = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }`,
    fragmentShader: `
      uniform vec3 uColor, uFondo, uGlow;
      uniform float uPaso, uOpacidad, uRadio, uGlowFuerza;
      varying vec3 vMundo;
      void main() {
        vec2 coord = vMundo.xz / uPaso;
        vec2 g = abs(fract(coord - 0.5) - 0.5) / max(fwidth(coord), vec2(0.002));
        float linea = 1.0 - min(min(g.x, g.y), 1.0);
        vec2 coordM = vMundo.xz / (uPaso * 4.0);
        vec2 gM = abs(fract(coordM - 0.5) - 0.5) / max(fwidth(coordM), vec2(0.002));
        float mayor = 1.0 - min(min(gM.x, gM.y), 1.0);
        float dist = length(vMundo.xz);
        float fade = 1.0 - smoothstep(uRadio * 0.22, uRadio, dist);
        float glow = exp(-dist * 0.14) * uGlowFuerza;
        vec3 col = mix(uFondo, uColor, clamp(linea * 0.7 + mayor * 0.55, 0.0, 1.0)) + uGlow * glow;
        float alpha = clamp((linea * 0.62 + mayor * 0.48 + glow * 0.5) * fade * uOpacidad, 0.0, 1.0);
        gl_FragColor = vec4(col, alpha);
      }`,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(tam, tam), m);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = op.y ?? 0.004;
  mesh.renderOrder = 0;
  mesh.userData.sinAO = true;
  mesh.setColor = (colLinea, colGlow, opacidad) => {
    if (colLinea) U.uColor.value.copy(color(colLinea));
    if (colGlow) U.uGlow.value.copy(color(colGlow));
    if (opacidad !== undefined) U.uOpacidad.value = opacidad;
  };
  mesh.uniforms = U;
  escena.add(mesh);
  return mesh;
}

// crucesEditorial(g, t, op) → retícula de cruces '+' minimalistas para plató crema editorial (capa 2D)
function crucesEditorial(gg, t, op = {}) {
  const alfa = op.alfa ?? 1;
  if (alfa <= 0.005) return;
  const k = u();
  const paso = (op.paso ?? 155) * k;
  const brazo = (op.brazo ?? 9) * k;
  const col1 = op.color || '#18a355';
  const col2 = op.colorSec || '#7c3aed';
  const offX = ((op.velX ?? 0) * t) % paso;
  const offY = ((op.velY ?? 0) * t) % paso;
  gg.save();
  gg.lineWidth = (op.grosor ?? 2.0) * k;
  gg.lineCap = 'round';
  const cols = Math.ceil(W / paso) + 2;
  const rows = Math.ceil(H / paso) + 2;
  const x0 = (W - (cols - 2) * paso) / 2 + offX;
  const y0 = (H - (rows - 2) * paso) / 2 + offY;
  for (let r = -1; r < rows; r++) {
    for (let c = -1; c < cols; c++) {
      const x = x0 + c * paso;
      const y = y0 + r * paso;
      const nx = Math.abs(x / W - 0.5) * 2;
      const ny = Math.abs(y / H - 0.5) * 2;
      const vig = 1 - Math.min(0.65, (nx * nx + ny * ny) * 0.25);
      gg.globalAlpha = alfa * (op.opacidad ?? 0.36) * vig;
      gg.strokeStyle = ((r + c) % 3 === 0) ? col2 : col1;
      gg.beginPath();
      gg.moveTo(x - brazo, y); gg.lineTo(x + brazo, y);
      gg.moveTo(x, y - brazo); gg.lineTo(x, y + brazo);
      gg.stroke();
    }
  }
  gg.restore();
}

// campoCubos({cantidad, semilla, colores, radioMin, radioMax, yBase}) → campo de cubos 3D biselados al fondo
function campoCubos(op = {}) {
  const n = op.cantidad ?? 110;
  const rnd = azar(op.semilla ?? 42);
  const geo = new RoundedBoxGeometry(1, 1, 1, 2, 0.14);
  const m = new THREE.MeshPhysicalMaterial({ color: '#ffffff', roughness: 0.36, metalness: 0.08, clearcoat: 0.35 });
  const im = new THREE.InstancedMesh(geo, m, n);
  im.castShadow = true; im.receiveShadow = true; im.frustumCulled = false;
  const items = [];
  const xSpan = op.ancho ?? 11.5;
  const zMin = op.zMin ?? -2.4, zMax = op.zMax ?? -9.2;
  for (let i = 0; i < n; i++) {
    const s = 0.18 + Math.pow(rnd(), 1.4) * 0.36;
    const x = (rnd() - 0.5) * xSpan;
    const z = zMin + rnd() * (zMax - zMin);
    const apilado = rnd() < 0.35 ? s * (0.85 + rnd() * 1.1) : 0;
    const flota = rnd() < 0.22;
    items.push({
      x, z, s,
      y: s / 2 + apilado + (flota ? 0.35 + rnd() * 1.2 : 0),
      flota,
      rx: (rnd() - 0.5) * (flota ? 0.7 : 0.08),
      ry: rnd() * Math.PI * 2,
      rz: (rnd() - 0.5) * (flota ? 0.7 : 0.08),
      fase: rnd() * Math.PI * 2,
      vel: 0.6 + rnd() * 0.9,
      slotColor: rnd() < 0.16 ? 2 : (rnd() < 0.52 ? 1 : 0),
    });
  }
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), sc = new THREE.Vector3();
  const paletaActual = (op.colores || ['#323045', '#524f68', '#7c3aed']).map(color);
  im.setPaleta = (cols) => {
    const cs = cols.map(color);
    items.forEach((it, i) => im.setColorAt(i, cs[it.slotColor % cs.length]));
    if (im.instanceColor) im.instanceColor.needsUpdate = true;
  };
  im.setPaleta(paletaActual);
  im.pintar = (t, cfg = {}) => {
    const yBase = cfg.yBase ?? (op.yBase ?? 0);
    const kEsc = cfg.escala ?? 1;
    const amp = cfg.flotar ?? 1;
    for (let i = 0; i < n; i++) {
      const it = items[i];
      const bob = it.flota ? Math.sin(t * 1.5 * it.vel + it.fase) * 0.14 * amp : Math.sin(t * 0.9 * it.vel + it.fase) * 0.015 * amp;
      p.set(it.x, yBase + it.y + bob, it.z);
      e.set(it.rx + (it.flota ? t * 0.28 * it.vel : 0), it.ry + (it.flota ? t * 0.35 * it.vel : 0), it.rz);
      q.setFromEuler(e);
      const ss = Math.max(0.0001, it.s * kEsc);
      sc.set(ss, ss, ss);
      m4.compose(p, q, sc);
      im.setMatrixAt(i, m4);
    }
    im.instanceMatrix.needsUpdate = true;
  };
  im.pintar(0);
  escena.add(im);
  return im;
}

// placa3d({ancho, alto, grosor, radio, colorFondo, bordeColor, bordeEmisivo, tipo:'pildora'|'tarjeta'|'icono', texto, colorTexto, dibujar, dinamica})
function placa3d(op = {}) {
  const w = op.ancho ?? 2.2, h = op.alto ?? 0.62, d = op.grosor ?? 0.16;
  const radio = op.radio ?? Math.min(w, h) * 0.14;
  const gq = new THREE.Group();
  const colCuerpo = op.colorFondo || (op.tipo === 'tarjeta' ? '#faf8f2' : '#168a43');
  const matCuerpo = op.tipo === 'tarjeta'
    ? mat.plastico(colCuerpo, { roughness: 0.44, clearcoat: 0.28 })
    : mat.brillante(colCuerpo, { roughness: 0.22, clearcoat: 0.85, clearcoatRoughness: 0.12 });
  const cuerpo = caja(w, h, d, matCuerpo, radio, 4);
  gq.add(cuerpo);

  if (op.bordeColor) {
    const bw = op.bordeAncho ?? 0.065;
    const matBorde = op.bordeEmisivo
      ? mat.emisivo(op.bordeColor, op.bordeEmisivo, { roughness: 0.25 })
      : mat.brillante(op.bordeColor, { roughness: 0.2 });
    const marco = caja(w + bw * 2, h + bw * 2, d * 0.78, matBorde, radio + bw * 0.6, 4);
    marco.position.z = -d * 0.08;
    gq.add(marco);
  }

  const cw = op.pxW ?? 1024;
  const ch = op.pxH ?? Math.max(128, Math.round(cw * (h / w)));
  const c = document.createElement('canvas');
  c.width = cw; c.height = ch;
  const gg = c.getContext('2d');
  const tx = new THREE.CanvasTexture(c);
  tx.colorSpace = THREE.SRGBColorSpace;
  tx.anisotropy = 8;

  const dibujarCara = (estado) => {
    gg.clearRect(0, 0, cw, ch);
    const rr = (radio / Math.min(w, h)) * Math.min(cw, ch) * 0.92;
    gg.save();
    gg.beginPath(); gg.roundRect(4, 4, cw - 8, ch - 8, rr); gg.clip();
    if (op.dibujar) {
      op.dibujar(gg, cw, ch, estado);
    } else {
      // pildora por defecto: degradado sutil + brillo superior + texto bold centrado
      const gr = gg.createLinearGradient(0, 0, 0, ch);
      gr.addColorStop(0, colCuerpo);
      gr.addColorStop(1, colCuerpo);
      gg.fillStyle = gr;
      gg.fillRect(0, 0, cw, ch);
      const hi = gg.createLinearGradient(0, 0, 0, ch * 0.45);
      hi.addColorStop(0, 'rgba(255,255,255,0.22)');
      hi.addColorStop(1, 'rgba(255,255,255,0)');
      gg.fillStyle = hi;
      gg.fillRect(0, 0, cw, ch * 0.45);
      if (op.texto) {
        const tam = Math.round(ch * (op.escalaTexto ?? 0.56));
        gg.fillStyle = op.colorTexto || '#ffffff';
        gg.font = `800 ${tam}px Inter`;
        gg.textAlign = 'center';
        gg.textBaseline = 'middle';
        gg.fillText(op.texto, cw / 2, ch / 2 + tam * 0.04);
      }
    }
    gg.restore();
    tx.needsUpdate = true;
  };
  dibujarCara(op.estadoInicial);

  const matCara = new THREE.MeshPhysicalMaterial({
    map: tx,
    transparent: true,
    roughness: op.tipo === 'tarjeta' ? 0.46 : 0.22,
    clearcoat: op.tipo === 'tarjeta' ? 0.22 : 0.72,
    clearcoatRoughness: 0.14,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    ...(op.caraEmisiva ? { emissive: color('#ffffff'), emissiveMap: tx, emissiveIntensity: op.caraEmisiva } : {}),
  });
  const cara = new THREE.Mesh(new THREE.PlaneGeometry(w * 0.96, h * 0.94), matCara);
  cara.position.z = d / 2 + 0.003;
  cara.castShadow = false; cara.receiveShadow = true;
  gq.add(cara);
  gq.actualizar = dibujarCara;
  gq.userData.textura = tx;
  gq.userData.cuerpo = cuerpo;
  return gq;
}

// orbeMascota({color, acento, radio}) → núcleo/mascota 3D articulado con pantalla facial dinámica y brazos
function orbeMascota(op = {}) {
  const R = op.radio ?? 1.02;
  const colPrin = op.color || '#7c3aed';
  const colCla = op.colorClaro || '#a78bfa';
  const colOsc = op.colorOscuro || '#1b1828';
  const raiz = new THREE.Group();

  const mPrin = mat.brillante(colPrin, { roughness: 0.22, clearcoat: 0.95 });
  const mCla = mat.brillante(colCla, { roughness: 0.26, clearcoat: 0.8 });
  const mMetal = mat.cepillado('#d8dce6', { roughness: 0.32 });
  const mOsc = mat.brillante(colOsc, { roughness: 0.26, clearcoat: 0.7 });
  const mGlow = mat.luz(colCla, 2.8);

  // 1. Anillo exterior segmentado (8 placas biseladas alrededor del núcleo)
  const aroGrupo = new THREE.Group();
  const baseAro = toro(R * 0.86, R * 0.145, mOsc);
  aroGrupo.add(baseAro);
  const aroGlow = toro(R * 0.74, R * 0.026, mGlow);
  aroGlow.position.z = R * 0.12;
  aroGrupo.add(aroGlow);

  for (let i = 0; i < 8; i++) {
    const ang = (i / 8) * Math.PI * 2 + Math.PI / 8;
    const seg = caja(R * 0.50, R * 0.24, R * 0.34, i % 2 === 0 ? mPrin : mCla, R * 0.045, 3);
    seg.position.set(Math.cos(ang) * R * 0.92, Math.sin(ang) * R * 0.92, 0);
    seg.rotation.z = ang + Math.PI / 2;
    const remache = cilindroBisel(R * 0.055, R * 0.37, mMetal, { bisel: R * 0.015, seg: 18 });
    remache.rotation.x = Math.PI / 2;
    remache.position.set(Math.cos(ang + Math.PI / 8) * R * 0.94, Math.sin(ang + Math.PI / 8) * R * 0.94, 0);
    aroGrupo.add(seg, remache);
  }
  raiz.add(aroGrupo);

  // 2. Halo de 28 rayos radiales pulsantes detrás del anillo
  const haloGrupo = new THREE.Group();
  haloGrupo.position.z = -R * 0.22;
  const mRayo = mat.luz('#c4b5fd', 2.4);
  for (let i = 0; i < 28; i++) {
    const ang = (i / 28) * Math.PI * 2;
    const largo = (i % 2 === 0 ? 0.24 : 0.14) * R;
    const rayo = caja(R * 0.028, largo, R * 0.02, mRayo, R * 0.006, 2);
    rayo.castShadow = false;
    rayo.position.set(Math.cos(ang) * (R * 1.24 + largo * 0.35), Math.sin(ang) * (R * 1.24 + largo * 0.35), 0);
    rayo.rotation.z = ang - Math.PI / 2;
    haloGrupo.add(rayo);
  }
  raiz.add(haloGrupo);

  // 3. Cabina central + pantalla facial circular dinámica (512x512)
  const cascoTras = cilindroBisel(R * 0.72, R * 0.42, mOsc, { bisel: R * 0.05, seg: 48 });
  cascoTras.rotation.x = Math.PI / 2;
  cascoTras.position.z = -R * 0.10;
  raiz.add(cascoTras);

  const cCara = document.createElement('canvas');
  cCara.width = 512; cCara.height = 512;
  const gCara = cCara.getContext('2d');
  const txCara = new THREE.CanvasTexture(cCara);
  txCara.colorSpace = THREE.SRGBColorSpace;
  txCara.anisotropy = 8;

  function dibujarCara(expresion = 'feliz', t = 0, miradaX = 0, miradaY = 0) {
    const Wc = 512, cx = 256, cy = 256;
    gCara.clearRect(0, 0, Wc, Wc);
    // Fondo claro luminoso con halo radial suave
    const bg = gCara.createRadialGradient(cx, cy - 30, 20, cx, cy, 250);
    bg.addColorStop(0, '#ffffff');
    bg.addColorStop(0.68, '#ebe7f8');
    bg.addColorStop(1, '#c5bce4');
    gCara.fillStyle = bg;
    gCara.beginPath(); gCara.arc(cx, cy, 252, 0, Math.PI * 2); gCara.fill();

    // Hélice/diafragma decorativo girando sutilmente detrás de la cara
    gCara.save();
    gCara.translate(cx, cy);
    gCara.rotate(t * 0.55);
    gCara.fillStyle = 'rgba(139, 92, 246, 0.12)';
    for (let i = 0; i < 6; i++) {
      gCara.rotate(Math.PI / 3);
      gCara.beginPath();
      gCara.roundRect(24, -18, 175, 44, 22);
      gCara.fill();
    }
    gCara.restore();

    // Esfera facial blanca central con sombra suave
    gCara.save();
    gCara.shadowColor = 'rgba(67, 41, 130, 0.25)';
    gCara.shadowBlur = 24;
    gCara.fillStyle = '#fcfbff';
    gCara.beginPath(); gCara.arc(cx + miradaX * 14, cy + 8 + miradaY * 10, 118, 0, Math.PI * 2); gCara.fill();
    gCara.restore();
    gCara.strokeStyle = 'rgba(124, 58, 237, 0.28)';
    gCara.lineWidth = 6;
    gCara.beginPath(); gCara.arc(cx + miradaX * 14, cy + 8 + miradaY * 10, 118, 0, Math.PI * 2); gCara.stroke();

    const fx = cx + miradaX * 18, fy = cy + 8 + miradaY * 12;
    const parpadeo = ((t % 3.4) > 3.24) && expresion !== 'feliz';

    // Mejillas ruborizadas suaves
    gCara.fillStyle = 'rgba(244, 114, 182, 0.22)';
    gCara.beginPath(); gCara.ellipse(fx - 64, fy + 18, 18, 10, 0, 0, Math.PI * 2); gCara.fill();
    gCara.beginPath(); gCara.ellipse(fx + 64, fy + 18, 18, 10, 0, 0, Math.PI * 2); gCara.fill();

    gCara.strokeStyle = '#1f1833';
    gCara.fillStyle = '#1f1833';
    gCara.lineCap = 'round';
    gCara.lineJoin = 'round';

    if (expresion === 'feliz') {
      gCara.lineWidth = 14;
      [-42, 42].forEach(ox => {
        gCara.beginPath(); gCara.arc(fx + ox, fy - 12, 22, Math.PI * 1.12, Math.PI * 1.88); gCara.stroke();
      });
      // Boca abierta sonriente
      gCara.fillStyle = '#2d1c47';
      gCara.beginPath(); gCara.arc(fx, fy + 16, 28, 0, Math.PI); gCara.closePath(); gCara.fill();
      gCara.fillStyle = '#f472b6';
      gCara.beginPath(); gCara.ellipse(fx, fy + 34, 15, 9, 0, 0, Math.PI * 2); gCara.fill();
    } else if (expresion === 'esfuerzo') {
      // Cejas decididas + ojos firmes con brillo + sonrisa retadora
      [-40, 40].forEach((ox, idx) => {
        const dir = idx === 0 ? 1 : -1;
        if (parpadeo) {
          gCara.lineWidth = 9;
          gCara.beginPath(); gCara.moveTo(fx + ox - 16, fy - 8); gCara.lineTo(fx + ox + 16, fy - 8); gCara.stroke();
        } else {
          gCara.fillStyle = '#1f1833';
          gCara.beginPath(); gCara.ellipse(fx + ox, fy - 6, 13, 16, 0, 0, Math.PI * 2); gCara.fill();
          gCara.fillStyle = '#ffffff';
          gCara.beginPath(); gCara.arc(fx + ox - 4, fy - 12, 5, 0, Math.PI * 2); gCara.fill();
        }
        gCara.strokeStyle = '#1f1833';
        gCara.lineWidth = 10;
        gCara.beginPath();
        gCara.moveTo(fx + ox - 20 * dir, fy - 34);
        gCara.lineTo(fx + ox + 18 * dir, fy - 22);
        gCara.stroke();
      });
      gCara.lineWidth = 9;
      gCara.beginPath(); gCara.arc(fx, fy + 18, 20, 0.15 * Math.PI, 0.85 * Math.PI); gCara.stroke();
    } else if (expresion === 'sorpresa') {
      [-40, 40].forEach(ox => {
        gCara.fillStyle = '#1f1833';
        gCara.beginPath(); gCara.arc(fx + ox, fy - 12, 18, 0, Math.PI * 2); gCara.fill();
        gCara.fillStyle = '#ffffff';
        gCara.beginPath(); gCara.arc(fx + ox - 6, fy - 18, 6, 0, Math.PI * 2); gCara.fill();
        gCara.beginPath(); gCara.arc(fx + ox + 5, fy - 6, 3, 0, Math.PI * 2); gCara.fill();
      });
      gCara.fillStyle = '#2d1c47';
      gCara.beginPath(); gCara.ellipse(fx, fy + 28, 16, 20, 0, 0, Math.PI * 2); gCara.fill();
    } else {
      // 'enfoque' / 'guino'
      [-40, 40].forEach((ox, idx) => {
        if (parpadeo || (expresion === 'guino' && idx === 1)) {
          gCara.lineWidth = 10;
          gCara.beginPath(); gCara.arc(fx + ox, fy - 8, 18, Math.PI * 1.15, Math.PI * 1.85); gCara.stroke();
        } else {
          gCara.fillStyle = '#1f1833';
          gCara.beginPath(); gCara.ellipse(fx + ox, fy - 10, 14, 18, 0, 0, Math.PI * 2); gCara.fill();
          gCara.fillStyle = '#ffffff';
          gCara.beginPath(); gCara.arc(fx + ox - 5, fy - 16, 5.5, 0, Math.PI * 2); gCara.fill();
        }
      });
      gCara.lineWidth = 9;
      gCara.beginPath(); gCara.arc(fx, fy + 15, 22, 0.12 * Math.PI, 0.88 * Math.PI); gCara.stroke();
    }
    txCara.needsUpdate = true;
  }
  dibujarCara('feliz', 0);

  const pantalla = new THREE.Mesh(
    new THREE.CircleGeometry(R * 0.69, 48),
    new THREE.MeshStandardMaterial({ map: txCara, emissive: '#ffffff', emissiveMap: txCara, emissiveIntensity: 0.14, roughness: 0.34 })
  );
  pantalla.position.z = R * 0.125;
  raiz.add(pantalla);

  // Pequeña consola interior abajo de la pantalla
  const consola = caja(R * 0.72, R * 0.08, R * 0.22, mOsc, R * 0.02);
  consola.position.set(0, -R * 0.42, R * 0.22);
  raiz.add(consola);

  // 4. Tapa / corona superior elevable + emblema 3D giratorio dentro
  const tapaGrupo = new THREE.Group();
  tapaGrupo.position.set(0, R * 0.94, 0);
  const corona = cilindroBisel(R * 0.62, R * 0.24, mOsc, { bisel: R * 0.04, seg: 48 });
  const anilloCorona = toro(R * 0.56, R * 0.024, mGlow);
  anilloCorona.rotation.x = Math.PI / 2;
  anilloCorona.position.y = R * 0.11;
  const emblema = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * Math.PI * 2;
    const petalo = caja(R * 0.22, R * 0.08, R * 0.12, mCla, R * 0.02);
    petalo.position.set(Math.cos(a) * R * 0.16, -R * 0.16, Math.sin(a) * R * 0.16);
    petalo.rotation.y = -a + 0.4;
    emblema.add(petalo);
  }
  tapaGrupo.add(corona, anilloCorona, emblema);
  raiz.add(tapaGrupo);

  // 5. Medallón inferior
  const medallon = new THREE.Group();
  medallon.position.set(0, -R * 1.02, R * 0.14);
  const medDisco = cilindroBisel(R * 0.24, R * 0.10, mPrin, { bisel: R * 0.025, seg: 32 });
  medDisco.rotation.x = Math.PI / 2;
  const medAro = toro(R * 0.22, R * 0.02, mMetal);
  medAro.position.z = R * 0.05;
  medallon.add(medDisco, medAro);
  raiz.add(medallon);

  // 6. Brazos robóticos articulados (izq y der)
  const brazos = [];
  [-1, 1].forEach(lado => {
    const hombro = new THREE.Group();
    hombro.position.set(lado * R * 0.96, -R * 0.06, R * 0.06);
    const bolaH = esfera(R * 0.13, mMetal, 20);
    const brSup = cilindroBisel(R * 0.085, R * 0.44, mPrin, { bisel: R * 0.025, seg: 20 });
    brSup.rotation.z = Math.PI / 2;
    brSup.position.x = lado * R * 0.26;
    const codo = new THREE.Group();
    codo.position.set(lado * R * 0.50, 0, 0);
    const bolaC = esfera(R * 0.10, mMetal, 18);
    const ant = cilindroBisel(R * 0.075, R * 0.42, mCla, { bisel: R * 0.02, seg: 20 });
    ant.rotation.z = Math.PI / 2;
    ant.position.x = lado * R * 0.22;
    const pinza = new THREE.Group();
    pinza.position.set(lado * R * 0.45, 0, 0);
    const d1 = caja(R * 0.20, R * 0.05, R * 0.06, mMetal, R * 0.015);
    d1.position.set(lado * R * 0.10, R * 0.07, 0); d1.rotation.z = lado * -0.22;
    const d2 = caja(R * 0.20, R * 0.05, R * 0.06, mMetal, R * 0.015);
    d2.position.set(lado * R * 0.10, -R * 0.07, 0); d2.rotation.z = lado * 0.22;
    pinza.add(d1, d2);
    codo.add(bolaC, ant, pinza);
    hombro.add(bolaH, brSup, codo);
    raiz.add(hombro);
    brazos.push({ hombro, codo, pinza, lado });
  });

  raiz.animar = (t, cfg = {}) => {
    const exp = cfg.expresion || 'feliz';
    dibujarCara(exp, t, cfg.miradaX ?? 0, cfg.miradaY ?? 0);
    haloGrupo.rotation.z = t * 0.28;
    const pulsoHalo = 1 + 0.045 * Math.sin(t * 4.5);
    haloGrupo.scale.set(pulsoHalo, pulsoHalo, 1);
    const apTapa = cfg.tapa ?? 0.35;
    tapaGrupo.position.y = R * (0.90 + apTapa * 0.32 + Math.sin(t * 2.8) * 0.03);
    tapaGrupo.rotation.z = Math.sin(t * 1.4) * 0.05;
    emblema.rotation.y = t * 2.2;
    medallon.rotation.z = Math.sin(t * 2.0) * 0.08;

    const modoB = cfg.brazos || 'celebrar';
    brazos.forEach(({ hombro, codo, lado }) => {
      const wave = Math.sin(t * 4.0 + (lado > 0 ? 0.5 : 0));
      if (modoB === 'celebrar') {
        hombro.rotation.set(0.15, -lado * 0.15, lado * (0.18 + wave * 0.10));
        codo.rotation.set(0, 0, lado * (1.28 + wave * 0.12));
      } else if (modoB === 'sostener') {
        hombro.rotation.set(0.32, -lado * 0.52, lado * -0.46);
        codo.rotation.set(0.28, -lado * 0.45, lado * -0.32);
      } else if (modoB === 'empujar') {
        hombro.rotation.set(0.22, -lado * 0.25, lado * (-0.55 + wave * 0.08));
        codo.rotation.set(0.15, 0, lado * -0.45);
      } else {
        hombro.rotation.set(0, 0, lado * (-0.28 + wave * 0.06));
        codo.rotation.set(0, 0, lado * (-0.35 + wave * 0.08));
      }
    });
  };
  raiz.animar(0);
  Object.assign(raiz.userData, { aroGrupo, haloGrupo, tapaGrupo, emblema, brazos });
  return raiz;
}

// panelCruces({ancho, alto, paso, brazo, color, colorSec, fondo, opacidad}) → fondo/suelo 3D con cruces '+' detrás del 3D
function panelCruces(op = {}) {
  const w = op.ancho ?? 24, h = op.alto ?? 24;
  const tx = textura2d(1024, 1024, (gg, cw, ch) => {
    gg.fillStyle = op.fondo || '#f6f3eb';
    gg.fillRect(0, 0, cw, ch);
    const n = op.celdas ?? 8;
    const paso = cw / n;
    const brazo = op.brazo ?? 10;
    gg.lineWidth = op.grosor ?? 3.2;
    gg.lineCap = 'round';
    for (let r = 0; r <= n; r++) {
      for (let c = 0; c <= n; c++) {
        const x = c * paso, y = r * paso;
        gg.strokeStyle = ((r + c) % 3 === 0) ? (op.colorSec || '#8b5cf6') : (op.color || '#16a34a');
        gg.globalAlpha = op.opacidad ?? 0.42;
        gg.beginPath();
        gg.moveTo(x - brazo, y); gg.lineTo(x + brazo, y);
        gg.moveTo(x, y - brazo); gg.lineTo(x, y + brazo);
        gg.stroke();
      }
    }
  });
  tx.wrapS = tx.wrapT = THREE.RepeatWrapping;
  tx.repeat.set(op.repetirX ?? 3, op.repetirY ?? 3);
  const m = new THREE.MeshBasicMaterial({ map: tx, transparent: !!op.transparente, opacity: op.alfa ?? 1, depthWrite: !op.transparente });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), m);
  mesh.receiveShadow = false; mesh.castShadow = false;
  mesh.userData.sinAO = true;
  return mesh;
}

// tuboConico(curva, radioFn, segLargo, segRad, m) → malla orgánica 100 % lisa y continua de radio variable
function tuboConico(curva3d, radioFn, segLargo = 28, segRad = 20, m = null) {
  const frames = curva3d.computeFrenetFrames(segLargo, false);
  const pos = [], uvs = [], idx = [];
  const p = new THREE.Vector3(), n = new THREE.Vector3(), b = new THREE.Vector3(), v = new THREE.Vector3();
  for (let i = 0; i <= segLargo; i++) {
    const u_ = i / segLargo;
    curva3d.getPointAt(u_, p);
    const rad = radioFn(u_);
    const rx = Array.isArray(rad) ? rad[0] : rad;
    const ry = Array.isArray(rad) ? rad[1] : rad;
    n.copy(frames.normals[i]);
    b.copy(frames.binormals[i]);
    for (let j = 0; j <= segRad; j++) {
      const th = (j / segRad) * Math.PI * 2;
      const cs = Math.cos(th), sn = Math.sin(th);
      v.copy(p).addScaledVector(n, cs * rx).addScaledVector(b, sn * ry);
      pos.push(v.x, v.y, v.z);
      uvs.push(j / segRad, u_);
    }
  }
  const stride = segRad + 1;
  for (let i = 0; i < segLargo; i++) {
    for (let j = 0; j < segRad; j++) {
      const a = i * stride + j, b_ = (i + 1) * stride + j, c = (i + 1) * stride + j + 1, d = i * stride + j + 1;
      idx.push(a, b_, d, b_, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  return malla(geo, m || mat.mate());
}

// mascotaYacuruna({colorPiel, colorVientre, colorAcento, colorOro, escala})
// → Delfín rosado amazónico (Boto) masculino estilo Yacuruna-Tech 3D esculpido con malla continua y lip-sync.
function mascotaYacuruna(op = {}) {
  const S = op.escala ?? 1.0;
  // Paleta coral-perlado noble de delfín rosado macho adulto del Amazonas + Yacuruna Tech
  const colPiel = op.colorPiel || '#d8829a';
  const colLomo = op.colorLomo || '#bd627e';
  const colVientre = op.colorVientre || '#f5dfe7';
  const colTraje = op.colorTraje || '#0f1c29';
  const colTraje2 = op.colorTrajeSec || '#1c3042';
  const colAcento = op.colorAcento || '#14b8a6';
  const colNeon = op.colorNeon || '#2dd4bf';
  const colOro = op.colorOro || '#f59e0b';

  const raiz = new THREE.Group();

  const mPiel = mat.brillante(colPiel, { roughness: 0.34, clearcoat: 0.38, clearcoatRoughness: 0.28 });
  const mLomo = mat.brillante(colLomo, { roughness: 0.36, clearcoat: 0.35 });
  const mVientre = mat.plastico(colVientre, { roughness: 0.44, clearcoat: 0.22 });
  const mTraje = mat.brillante(colTraje, { roughness: 0.28, clearcoat: 0.72 });
  const mTraje2 = mat.cepillado(colTraje2, { metalness: 0.55, roughness: 0.30 });
  const mOro = mat.metal(colOro, { roughness: 0.22, metalness: 0.90 });
  const mNeon = mat.luz(colNeon, 2.7);
  const mCeja = mat.mate('#3c182a', { roughness: 0.52 });
  const mBocaInt = mat.mate('#2d0d1c', { roughness: 0.88 });
  const mLengua = mat.plastico('#e86892', { roughness: 0.38 });

  // 1. Halo Amazónico-Tech (anillo geométrico oro + turquesa bioluminiscente detrás)
  const haloGrupo = new THREE.Group();
  haloGrupo.position.set(0, 0.14, -0.52);
  const aroExt = toro(1.18, 0.016, mOro);
  aroExt.castShadow = false;
  const aroInt = new THREE.Group();
  const aroTurq = toro(1.00, 0.020, mNeon);
  aroTurq.castShadow = false;
  aroInt.add(aroTurq);
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2;
    const largo = i % 2 === 0 ? 0.14 : 0.075;
    const glifo = caja(0.026, largo, 0.018, i % 4 === 0 ? mOro : mNeon, 0.006, 2);
    glifo.castShadow = false;
    glifo.position.set(Math.cos(a) * 1.18, Math.sin(a) * 1.18, 0);
    glifo.rotation.z = a + Math.PI / 2;
    aroInt.add(glifo);
  }
  haloGrupo.add(aroExt, aroInt);
  raiz.add(haloGrupo);

  const cuerpoRaiz = new THREE.Group();
  raiz.add(cuerpoRaiz);

  // 2. Torso atlético masculino en V con chaqueta Cyber-Yacuruna (cubre torso con elegancia!)
  const torso = new THREE.Group();
  torso.position.set(0, -0.26, 0);
  cuerpoRaiz.add(torso);

  // Cuerpo interno estilizado en V (hombros firmes, cintura esbelta -> transición limpia a cola)
  const perfilTorso = [
    [0.0, -0.44], [0.20, -0.40], [0.26, -0.18], [0.38, 0.14],
    [0.44, 0.36], [0.36, 0.50], [0.22, 0.58], [0.0, 0.60],
  ];
  const chaquetaBase = torno(perfilTorso, mTraje, 36);
  chaquetaBase.scale.set(1.06, 1.0, 0.78);
  torso.add(chaquetaBase);

  // Escote/pechera central en V (vientre perla del delfín asomando con porte masculino!)
  const shV = new THREE.Shape();
  shV.moveTo(-0.18, 0.48);
  shV.lineTo(0.18, 0.48);
  shV.lineTo(0.07, -0.08);
  shV.lineTo(-0.07, -0.08);
  shV.closePath();
  const pecheraV = extruir(shV, 0.12, mVientre, 0.025);
  pecheraV.position.set(0, 0.02, 0.27);
  torso.add(pecheraV);

  // Cuello alto cyber-Yacuruna con ribete dorado + hombreras atléticas angulares
  const cuelloAlto = cilindroBisel(0.27, 0.18, mTraje2, { bisel: 0.03, seg: 32 });
  cuelloAlto.scale.set(1.05, 1.0, 0.90);
  cuelloAlto.position.set(0, 0.50, -0.02);
  const aroCuello = toro(0.265, 0.020, mOro);
  aroCuello.rotation.x = Math.PI / 2;
  aroCuello.scale.set(1.06, 0.90, 1.0);
  aroCuello.position.set(0, 0.57, -0.02);
  torso.add(cuelloAlto, aroCuello);

  [-1, 1].forEach(lado => {
    // Solapa diagonal dorada + línea turquesa formando una V atlética en el pecho
    const ribeteV = caja(0.035, 0.54, 0.06, mOro, 0.01, 2);
    ribeteV.position.set(lado * 0.16, 0.22, 0.31);
    ribeteV.rotation.z = -lado * 0.22;
    const neonV = caja(0.022, 0.48, 0.05, mNeon, 0.008, 2);
    neonV.position.set(lado * 0.21, 0.22, 0.30);
    neonV.rotation.z = -lado * 0.22;
    // Hombrera estructurada masculina
    const hombrera = caja(0.30, 0.15, 0.36, mTraje2, 0.045, 3);
    hombrera.position.set(lado * 0.44, 0.40, 0.0);
    hombrera.rotation.z = -lado * 0.26;
    const filoH = caja(0.27, 0.028, 0.37, mOro, 0.008, 2);
    filoH.position.set(lado * 0.44, 0.46, 0.0);
    filoH.rotation.z = -lado * 0.26;
    torso.add(ribeteV, neonV, hombrera, filoH);
  });

  // Cinturón táctico dorado-oscuro en la cintura
  const cinto = cilindroBisel(0.295, 0.11, mTraje2, { bisel: 0.025, seg: 32 });
  cinto.scale.set(1.04, 1.0, 0.80);
  cinto.position.set(0, -0.15, 0);
  const hebilla = caja(0.16, 0.12, 0.08, mOro, 0.022, 3);
  hebilla.position.set(0, -0.15, 0.24);
  torso.add(cinto, hebilla);

  // Medallón pectoral hexagonal Yacuruna (pulsa con la voz!)
  const placaPecho = cilindroBisel(0.125, 0.055, mOro, { bisel: 0.014, seg: 6 });
  placaPecho.rotation.x = Math.PI / 2;
  placaPecho.position.set(0, 0.23, 0.34);
  const mCorePecho = mat.luz(colNeon, 2.7);
  const corePecho = cilindroBisel(0.082, 0.068, mCorePecho, { bisel: 0.010, seg: 6 });
  corePecho.rotation.x = Math.PI / 2;
  corePecho.position.set(0, 0.23, 0.345);
  torso.add(placaPecho, corePecho);

  // 3. Cola de delfín 100 % LISA Y CONTINUA (tuboConico, cero bolitas!)
  const colaGrupo = new THREE.Group();
  colaGrupo.position.set(0, -0.32, -0.02);
  const curvaCola = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.0, 0.08, 0.0),
    new THREE.Vector3(0.12, -0.26, -0.10),
    new THREE.Vector3(0.46, -0.32, -0.18),
    new THREE.Vector3(0.80, -0.06, -0.16),
    new THREE.Vector3(0.92, 0.14, -0.14),
  ]);
  const mallaCola = tuboConico(curvaCola, u_ => [mezcla(0.24, 0.062, Math.pow(u_, 0.85)), mezcla(0.20, 0.052, Math.pow(u_, 0.85))], 32, 22, mPiel);
  colaGrupo.add(mallaCola);

  // Anillo dorado-turquesa elegante en la base de la aleta caudal
  const aroCola = toro(0.075, 0.016, mOro);
  aroCola.position.set(0.86, 0.05, -0.15);
  aroCola.rotation.set(0.3, 0.4, 0.85);
  colaGrupo.add(aroCola);

  // Aleta caudal bilobulada elegante (curvas suaves estilizadas de delfín)
  const aletaCaudal = new THREE.Group();
  aletaCaudal.position.set(0.92, 0.14, -0.14);
  aletaCaudal.rotation.set(0.18, -0.32, -0.52);
  [-1, 1].forEach(s => {
    const sh = new THREE.Shape();
    sh.moveTo(0, 0);
    sh.bezierCurveTo(0.10, s * 0.16, 0.28, s * 0.34, 0.40, s * 0.32);
    sh.bezierCurveTo(0.32, s * 0.18, 0.24, s * 0.06, 0.12, 0);
    sh.closePath();
    const lob = extruir(sh, 0.04, mLomo, 0.016);
    aletaCaudal.add(lob);
  });
  colaGrupo.add(aletaCaudal);
  torso.add(colaGrupo);

  // Aleta dorsal aerodinámica detrás de la espalda
  const shDorsal = new THREE.Shape();
  shDorsal.moveTo(0, 0);
  shDorsal.bezierCurveTo(-0.04, 0.22, -0.18, 0.38, -0.38, 0.40);
  shDorsal.bezierCurveTo(-0.26, 0.22, -0.24, 0.10, -0.26, 0);
  shDorsal.closePath();
  const dorsal = extruir(shDorsal, 0.055, mLomo, 0.016);
  dorsal.rotation.y = Math.PI / 2;
  dorsal.position.set(0, 0.18, -0.32);
  torso.add(dorsal);

  // 4. Aletas pectorales orgánicas estilizadas (curvas, naturales, con brazalete cyber-dorado)
  const brazos = [];
  [-1, 1].forEach(lado => {
    const hombro = new THREE.Group();
    hombro.position.set(lado * 0.44, 0.30, 0.04);
    const bolaH = esfera(0.105, mPiel, 18);
    const shAleta = new THREE.Shape();
    shAleta.moveTo(0, 0.075);
    shAleta.bezierCurveTo(lado * 0.20, 0.10, lado * 0.42, 0.02, lado * 0.50, -0.12);
    shAleta.bezierCurveTo(lado * 0.44, -0.17, lado * 0.24, -0.12, 0, -0.065);
    shAleta.closePath();
    const aleta = extruir(shAleta, 0.065, mPiel, 0.022);
    aleta.position.set(lado * 0.05, 0, 0);
    const braz = cilindroBisel(0.078, 0.10, mTraje, { bisel: 0.014, seg: 20 });
    braz.rotation.z = Math.PI / 2 + lado * 0.18;
    braz.position.set(lado * 0.20, -0.01, 0);
    const brazNeon = toro(0.080, 0.013, mNeon);
    brazNeon.rotation.y = Math.PI / 2;
    brazNeon.rotation.x = lado * 0.18;
    brazNeon.position.set(lado * 0.20, -0.01, 0);
    const brazOro = toro(0.079, 0.011, mOro);
    brazOro.rotation.y = Math.PI / 2;
    brazOro.rotation.x = lado * 0.18;
    brazOro.position.set(lado * 0.15, 0.0, 0);
    hombro.add(bolaH, aleta, braz, brazNeon, brazOro);
    torso.add(hombro);
    brazos.push({ hombro, lado });
  });

  // 5. Cabeza aerodinámica continua de Delfín Rosado Amazónico masculino + hocico real de Boto + corona Yacuruna
  const cabeza = new THREE.Group();
  cabeza.position.set(0, 0.52, 0.02);
  cuerpoRaiz.add(cabeza);

  // Cráneo + melón esculpidos en UNA sola malla orgánica suave (sin bolas pegadas ni chichones!)
  const geoCraneo = new THREE.SphereGeometry(0.42, 42, 32);
  const pCr = geoCraneo.attributes.position;
  for (let i = 0; i < pCr.count; i++) {
    let x = pCr.getX(i), y = pCr.getY(i), z = pCr.getZ(i);
    // Perfil estilizado de delfín amazónico: más estrecho lateralmente, melón frontal suave arriba, nuca fluida
    x *= 0.88;
    y *= 0.90;
    z *= 1.06;
    if (z > 0 && y > -0.04) {
      // Prominencia suave del melón (frente del boto amazónico)
      const fMelon = Math.exp(-((y - 0.14) * (y - 0.14)) / 0.045) * Math.exp(-(x * x) / 0.09);
      z += fMelon * 0.14;
      y += fMelon * 0.04;
    }
    if (y < -0.06 && z > 0) {
      // Suavizar quijada hacia el nacimiento del hocico
      x *= 0.92;
    }
    pCr.setXYZ(i, x, y, z);
  }
  geoCraneo.computeVertexNormals();
  const craneo = malla(geoCraneo, mPiel);
  craneo.position.set(0, 0.13, -0.02);
  cabeza.add(craneo);

  // Garganta / quijada inferior clara integrada suavemente
  const garganta = esfera(0.27, mVientre, 28);
  garganta.scale.set(0.92, 0.58, 0.95);
  garganta.position.set(0, -0.05, 0.08);
  cabeza.add(garganta);

  // Hocico / Pico superior real de Delfín Amazónico (LatheGeometry 100 % sólido, largo y estilizado!)
  const picoSup = new THREE.Group();
  picoSup.position.set(0, 0.015, 0.34);
  const perfilPicoSup = [
    [0.0, 0.0], [0.165, 0.02], [0.150, 0.12], [0.118, 0.25],
    [0.086, 0.37], [0.060, 0.45], [0.032, 0.49], [0.0, 0.50],
  ];
  const mallaPicoSup = torno(perfilPicoSup, mPiel, 32);
  mallaPicoSup.rotation.x = Math.PI / 2 + 0.05;
  mallaPicoSup.scale.set(1.04, 1.0, 0.56);
  // Pequeña línea clara bajo el labio superior
  const labioSup = torno([[0.0, 0.04], [0.12, 0.06], [0.09, 0.24], [0.052, 0.41], [0.0, 0.44]], mat.brillante('#fff8fa', { roughness: 0.22 }), 24);
  labioSup.rotation.x = Math.PI / 2 + 0.05;
  labioSup.scale.set(0.92, 1.0, 0.22);
  labioSup.position.set(0, -0.022, 0.0);
  picoSup.add(mallaPicoSup, labioSup);
  cabeza.add(picoSup);

  // Cavidad bucal profunda (DENTRO de la cabeza, nunca sobresaliendo hacia fuera!)
  const bocaCav = esfera(0.11, mBocaInt, 18);
  bocaCav.scale.set(1.02, 0.55, 1.10);
  bocaCav.position.set(0, -0.032, 0.34);
  cabeza.add(bocaCav);

  // Mandíbula inferior estilizada y articulada (LatheGeometry sólida que pivota limpiamente al hablar!)
  const mandibula = new THREE.Group();
  mandibula.position.set(0, -0.035, 0.32);
  const perfilPicoInf = [
    [0.0, 0.0], [0.145, 0.02], [0.132, 0.12], [0.102, 0.25],
    [0.072, 0.37], [0.046, 0.44], [0.0, 0.46],
  ];
  const mallaPicoInf = torno(perfilPicoInf, mVientre, 28);
  mallaPicoInf.rotation.x = Math.PI / 2 - 0.02;
  mallaPicoInf.scale.set(0.98, 1.0, 0.48);
  mallaPicoInf.position.set(0, -0.012, 0.0);
  const lengua = esfera(0.058, mLengua, 16);
  lengua.scale.set(0.92, 0.32, 1.65);
  lengua.position.set(0, 0.008, 0.18);
  mandibula.add(mallaPicoInf, lengua);
  cabeza.add(mandibula);

  // Ojos masculinos carismáticos 3D bien integrados al frente-3/4 + cejas definidas
  const cejas = [], parpados = [];
  const mBlanco = mat.brillante('#ffffff', { roughness: 0.10, clearcoat: 1 });
  const mIris = mat.emisivo('#0d9488', 0.90, { color: color('#14b8a6'), roughness: 0.12 });
  const mPupila = mat.brillante('#071018', { roughness: 0.05 });
  const mBrillo = mat.luz('#ffffff', 2.4);

  [-1, 1].forEach(lado => {
    const ojoG = new THREE.Group();
    ojoG.position.set(lado * 0.19, 0.145, 0.362);
    ojoG.rotation.y = lado * 0.24;
    const globo = esfera(0.074, mBlanco, 24);
    globo.scale.set(1.04, 0.92, 0.78);
    const iris = esfera(0.046, mIris, 20);
    iris.scale.set(0.96, 0.96, 0.50);
    iris.position.set(0, 0, 0.048);
    const pupila = esfera(0.026, mPupila, 16);
    pupila.scale.set(0.95, 0.95, 0.46);
    pupila.position.set(0, 0, 0.060);
    const br1 = esfera(0.012, mBrillo, 10);
    br1.position.set(-0.017, 0.020, 0.070);

    const parpado = malla(
      new THREE.SphereGeometry(0.080, 20, 14, 0, Math.PI * 2, 0, Math.PI * 0.54),
      mPiel
    );
    parpado.scale.set(1.06, 0.94, 0.84);
    parpado.rotation.x = -0.58;
    ojoG.add(globo, iris, pupila, br1, parpado);
    cabeza.add(ojoG);
    parpados.push(parpado);

    // Ceja masculina firme y totalmente visible sobre el arco ocular
    const ceja = caja(0.148, 0.036, 0.046, mCeja, 0.015, 3);
    ceja.position.set(lado * 0.195, 0.232, 0.408);
    ceja.rotation.set(0.08, lado * 0.24, -lado * 0.17);
    cabeza.add(ceja);
    cejas.push({ mesh: ceja, lado });
  });

  // Corona / Diadema Yacuruna esculpida en V (oro cepillado + gema romboidal jade turquesa + visor fino)
  const corona = new THREE.Group();
  corona.position.set(0, 0.32, 0.04);
  const bandaC = toro(0.325, 0.026, mTraje);
  bandaC.rotation.x = Math.PI / 2 + 0.18;
  bandaC.scale.set(0.94, 1.10, 1.0);
  const ribeteC = toro(0.332, 0.013, mOro);
  ribeteC.rotation.x = Math.PI / 2 + 0.18;
  ribeteC.position.y = 0.018;
  ribeteC.scale.set(0.94, 1.10, 1.0);
  corona.add(bandaC, ribeteC);

  const shCorona = new THREE.Shape();
  shCorona.moveTo(-0.28, 0.0);
  shCorona.quadraticCurveTo(-0.15, 0.05, 0, 0.29);
  shCorona.quadraticCurveTo(0.15, 0.05, 0.28, 0.0);
  shCorona.quadraticCurveTo(0.13, 0.01, 0, 0.09);
  shCorona.quadraticCurveTo(-0.13, 0.01, -0.28, 0.0);
  shCorona.closePath();
  const diademaV = extruir(shCorona, 0.038, mOro, 0.011);
  diademaV.position.set(0, 0.01, 0.335);
  diademaV.rotation.x = -0.22;
  const gema = caja(0.094, 0.094, 0.050, mNeon, 0.014, 2);
  gema.position.set(0, 0.16, 0.330);
  gema.rotation.set(-0.22, 0, Math.PI / 4);
  corona.add(diademaV, gema);

  // Visor holográfico circular fino sobre el ojo derecho
  const aroVisor = toro(0.100, 0.008, mNeon, Math.PI * 1.5);
  aroVisor.position.set(0.205, -0.175, 0.408);
  aroVisor.rotation.set(0, 0.24, -0.4);
  const lenteVisor = new THREE.Mesh(
    new THREE.CircleGeometry(0.094, 24),
    new THREE.MeshBasicMaterial({ color: color('#2dd4bf'), transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false })
  );
  lenteVisor.position.set(0.205, -0.175, 0.408);
  lenteVisor.rotation.y = 0.24;
  corona.add(aroVisor, lenteVisor);
  cabeza.add(corona);

  raiz.scale.setScalar(S);

  function calcularHabla(t, palabras) {
    if (!palabras || !palabras.length) return 0;
    for (let i = 0; i < palabras.length; i++) {
      const p = palabras[i];
      const s = p.start ?? p.inicio ?? 0;
      const e = p.end ?? p.fin ?? s;
      if (t >= s - 0.02 && t <= e + 0.02) {
        const u_ = limitar((t - s) / Math.max(0.08, e - s));
        const envolvente = Math.sin(u_ * Math.PI);
        const silaba = 0.55 + 0.45 * Math.abs(Math.sin(t * 21.5 + i * 1.7));
        return limitar(envolvente * silaba * 1.15);
      }
    }
    return 0;
  }

  raiz.animar = (t, cfg = {}) => {
    const exp = cfg.expresion || 'hablar';
    const habla = cfg.habla !== undefined ? limitar(cfg.habla) : calcularHabla(t, cfg.palabras);

    aroExt.rotation.z = -t * 0.22;
    aroInt.rotation.z = t * 0.34;
    const pulso = 1 + 0.032 * Math.sin(t * 4.2) + habla * 0.038;
    haloGrupo.scale.set(pulso, pulso, 1);
    mCorePecho.color.copy(hdr(colNeon, 2.3 + habla * 2.2));

    // Pose 3/4 masculina segura (-0.34 rad ≈ -20°) para lucir perfil del hocico y cola curva!
    const giroBase = cfg.giroY ?? -0.34;
    cuerpoRaiz.position.y = Math.sin(t * 2.6) * 0.05;
    cuerpoRaiz.rotation.y = giroBase + Math.sin(t * 1.35) * 0.07;
    cuerpoRaiz.rotation.z = Math.sin(t * 1.8) * 0.03;

    // Aleta caudal ondeando con fluidez acuática
    colaGrupo.rotation.y = Math.sin(t * 3.6) * 0.12;
    aletaCaudal.rotation.y = -0.32 + Math.sin(t * 3.6 - 0.6) * 0.22;

    // Cabeza mirando al espectador con leve inclinación carismática mientras habla
    cabeza.rotation.x = -0.02 + habla * 0.06 + Math.sin(t * 2.1) * 0.025;
    cabeza.rotation.y = 0.12 + Math.sin(t * 1.7) * 0.06 + (cfg.miradaX ?? 0) * 0.18;
    cabeza.rotation.z = Math.sin(t * 2.5) * 0.03;

    // Lip-sync limpio en la mandíbula inferior
    mandibula.rotation.x = 0.02 + habla * 0.28 + (exp === 'sorpresa' ? 0.18 : 0);

    // Parpadeo natural cada 3.1 s manteniendo párpado ligeramente rasgado en reposo
    const cicloParp = t % 3.1;
    const pCierre = cicloParp > 2.94 ? Math.sin(((cicloParp - 2.94) / 0.16) * Math.PI) : 0;
    const baseParp = exp === 'sorpresa' ? -0.92 : -0.60;
    parpados.forEach(p => { p.rotation.x = mezcla(baseParp, 0.12, pCierre); });

    cejas.forEach(({ mesh, lado }) => {
      if (exp === 'esfuerzo') {
        mesh.position.y = 0.220;
        mesh.rotation.z = -lado * 0.28;
      } else if (exp === 'sorpresa' || exp === 'feliz') {
        mesh.position.y = 0.246;
        mesh.rotation.z = lado * 0.06;
      } else if (exp === 'enfoque') {
        mesh.position.y = 0.224;
        mesh.rotation.z = -lado * 0.22;
      } else {
        mesh.position.y = 0.232 + habla * 0.012;
        mesh.rotation.z = -lado * 0.15 + Math.sin(t * 3.0) * 0.035;
      }
    });

    // Pose asimétrica natural y masculina de aletas pectorales (cero postura en T!)
    const modoB = cfg.brazos || 'hablar';
    brazos.forEach(({ hombro, lado }) => {
      const wv = Math.sin(t * 4.8 + (lado > 0 ? 0.9 : 0));
      if (modoB === 'celebrar') {
        hombro.rotation.set(0.18, -lado * 0.20, lado * (0.55 + wv * 0.14));
      } else if (modoB === 'sostener') {
        hombro.rotation.set(0.45, -lado * 0.62, lado * -0.22);
      } else if (modoB === 'senalar') {
        if (lado > 0) hombro.rotation.set(0.35, -0.42, -0.68 + wv * 0.08);
        else hombro.rotation.set(0.08, 0.18, 0.42 + wv * 0.05);
      } else {
        // 'hablar': brazo derecho gesticula adelante con energía, izquierdo relajado con aplomo
        if (lado > 0) hombro.rotation.set(0.32 + habla * 0.20, -0.42, -0.28 + (0.14 + habla * 0.22) * wv);
        else hombro.rotation.set(0.12, 0.22, 0.44 + wv * 0.07);
      }
    });
  };

  raiz.animar(0);
  Object.assign(raiz.userData, { haloGrupo, cuerpoRaiz, torso, cabeza, mandibula, brazos, colaGrupo });
  return raiz;
}

// moduloHardware('gpu'|'ram'|'ssd', op) → hardware 3D detallado con radiografía y slots iluminables
function moduloHardware(tipo = 'gpu', op = {}) {
  const gq = new THREE.Group();
  const colLed = op.colorLed || '#22c55e';
  const colActivo = op.colorActivo || '#a855f7';
  const mOsc = mat.brillante('#171a24', { roughness: 0.28, clearcoat: 0.72 });
  const mChasis = mat.cepillado('#8e97a8', { metalness: 0.68, roughness: 0.30 });
  const mMetalClaro = mat.cepillado('#c6cdd9', { metalness: 0.75, roughness: 0.24 });
  const mPcb = mat.plastico('#243832', { roughness: 0.48, clearcoat: 0.24 });
  const mOro = mat.metal('#f0c24f', { roughness: 0.22 });
  const mCobre = mat.cepillado('#ee843c', { metalness: 0.78, roughness: 0.24 });
  const mLed = mat.luz(colLed, 2.5);

  function crearPedestal(w, h, d, etiqueta) {
    const p = new THREE.Group();
    const base_ = caja(w, h, d, mOsc, 0.03, 3);
    base_.position.y = h / 2;
    const barraLed = caja(w * 0.94, 0.022, d * 0.84, mLed, 0.006, 2);
    barraLed.position.y = h + 0.008;
    const tx = textura2d(512, 128, (gg, cw, ch) => {
      gg.fillStyle = '#0e1017';
      gg.fillRect(0, 0, cw, ch);
      gg.fillStyle = '#ffffff';
      gg.font = '800 58px Inter';
      gg.textAlign = 'center'; gg.textBaseline = 'middle';
      gg.fillText(etiqueta, cw / 2, ch / 2 + 2);
    });
    const rot = new THREE.Mesh(
      new THREE.PlaneGeometry(w * 0.90, h * 0.72),
      new THREE.MeshBasicMaterial({ map: tx })
    );
    rot.position.set(0, h / 2, d / 2 + 0.003);
    p.add(base_, barraLed, rot);
    return p;
  }

  const slots = [];
  const slotsMats = [];

  if (tipo === 'gpu') {
    const ped = crearPedestal(2.25, 0.32, 0.58, op.etiqueta || 'GRÁFICA · 8 GB');
    gq.add(ped);

    // Conector PCIe dorado + bracket lateral metálico
    const pcie = caja(1.05, 0.11, 0.05, mOro, 0.01);
    pcie.position.set(-0.1, 0.38, 0);
    const bracket = caja(0.08, 1.38, 0.36, mChasis, 0.015);
    bracket.position.set(-1.14, 1.04, 0.02);
    gq.add(pcie, bracket);

    // Placa PCB interna con trazas + chip GPU + 8 módulos VRAM
    const txPcb = textura2d(1024, 512, (gg, cw, ch) => {
      gg.fillStyle = '#253833';
      gg.fillRect(0, 0, cw, ch);
      gg.strokeStyle = 'rgba(130, 215, 165, 0.38)';
      gg.lineWidth = 3;
      for (let i = 0; i < 20; i++) {
        const y = 38 + i * 22;
        gg.beginPath(); gg.moveTo(40, y); gg.lineTo(cw - 40, y); gg.stroke();
      }
      gg.strokeStyle = 'rgba(220, 235, 228, 0.25)';
      gg.lineWidth = 2;
      for (let j = 0; j < 10; j++) {
        const x = 660 + j * 28;
        gg.beginPath(); gg.moveTo(x, 70); gg.lineTo(x, 440); gg.stroke();
      }
      gg.fillStyle = 'rgba(235, 245, 240, 0.65)';
      gg.font = '700 26px Inter';
      gg.fillText('VRAM · 8 GB GDDR6', 650, 120);
      gg.fillText('PCIe 4.0 x16', 650, 415);
    });
    const pcb = caja(2.08, 1.06, 0.08, mat.plastico('#2a403a', { map: txPcb, roughness: 0.42 }), 0.02);
    pcb.position.set(0, 0.96, -0.02);
    gq.add(pcb);

    // Chip GPU central
    const chipMarco = caja(0.38, 0.38, 0.085, mMetalClaro, 0.02);
    chipMarco.position.set(-0.10, 0.96, 0.03);
    const chipCore = caja(0.22, 0.22, 0.10, mat.metal('#2a303d', { roughness: 0.14 }), 0.01);
    chipCore.position.set(-0.10, 0.96, 0.035);
    gq.add(chipMarco, chipCore);

    // 8 módulos VRAM en herradura alrededor del chip central
    const posVram = [
      [-0.44, 1.24], [-0.10, 1.30], [0.24, 1.24],
      [-0.46, 0.96], [0.26, 0.96],
      [-0.44, 0.68], [-0.10, 0.62], [0.24, 0.68],
    ];
    posVram.forEach(([vx, vy]) => {
      const sm = mat.brillante('#3a4052', { roughness: 0.26, emissive: color(colActivo), emissiveIntensity: 0 });
      const chip = caja(0.165, 0.165, 0.08, sm, 0.018, 2);
      chip.position.set(vx, vy, 0.045);
      gq.add(chip);
      slots.push(chip);
      slotsMats.push(sm);
    });

    // Bloque disipador compacto (sube limpiamente sobre la PCB cuando se abre la radiografía)
    const disipador = new THREE.Group();
    disipador.position.set(0, 0.96, 0.06);
    const bloqueAl = caja(2.04, 0.56, 0.12, mChasis, 0.03);
    const nucleoCu = caja(0.46, 0.42, 0.16, mCobre, 0.025);
    nucleoCu.position.set(-0.10, 0, 0.03);
    const aletaGeo = new RoundedBoxGeometry(0.024, 0.52, 0.15, 1, 0.004);
    const aletas = instancias(aletaGeo, mMetalClaro, 30, (i, o) => {
      o.pos = [-0.94 + i * 0.065, 0, 0.01];
    });
    disipador.add(bloqueAl, nucleoCu, aletas);
    gq.add(disipador);

    // Carcasa frontal dual-fan (chasis gris titanio claro + biseles metálicos + 9 aspas bien legibles)
    const carcasa = new THREE.Group();
    carcasa.position.set(0, 0.96, 0.18);
    const frente = caja(2.14, 1.08, 0.18, mMetalClaro, 0.06, 4);
    const biselGris = caja(2.04, 0.98, 0.195, mChasis, 0.05, 3);
    const tiraTop = caja(1.60, 0.024, 0.04, mLed, 0.006, 2);
    tiraTop.position.set(0, 0.54, 0.02);
    carcasa.add(frente, biselGris, tiraTop);

    const fans = [];
    [-0.50, 0.50].forEach(fx => {
      const pozo = cilindroBisel(0.42, 0.12, mat.brillante('#1b1f2a', { roughness: 0.35 }), { bisel: 0.02, seg: 36 });
      pozo.rotation.x = Math.PI / 2;
      pozo.position.set(fx, 0, 0.06);
      const aroExt = toro(0.425, 0.014, mMetalClaro);
      aroExt.position.set(fx, 0, 0.112);
      const aroF = toro(0.40, 0.014, mLed);
      aroF.position.set(fx, 0, 0.116);
      const hub = new THREE.Group();
      hub.position.set(fx, 0, 0.105);
      const centro = cilindroBisel(0.115, 0.06, mMetalClaro, { bisel: 0.015, seg: 24 });
      centro.rotation.x = Math.PI / 2;
      hub.add(centro);
      for (let b = 0; b < 9; b++) {
        const ang = (b / 9) * Math.PI * 2;
        const aspa = caja(0.28, 0.08, 0.02, mat.plastico('#5b6476', { roughness: 0.30, clearcoat: 0.45 }), 0.006, 2);
        aspa.position.set(Math.cos(ang) * 0.21, Math.sin(ang) * 0.21, 0);
        aspa.rotation.set(0.32, 0, ang + 0.25);
        hub.add(aspa);
      }
      carcasa.add(pozo, aroExt, aroF, hub);
      fans.push(hub);
    });
    gq.add(carcasa);

    gq.animar = (t, cfg = {}) => {
      const abrir = limitar(cfg.abrir ?? 0);
      const vel = cfg.velFan ?? 7.5;
      fans.forEach((f, idx) => { f.rotation.z = t * vel * (idx === 0 ? 1 : -1); });
      disipador.position.y = 0.96 + abrir * 0.84;
      disipador.position.z = 0.06 - abrir * 0.04;
      carcasa.position.y = 0.96 + abrir * 1.48;
      carcasa.position.z = 0.18 + abrir * 0.12;
      carcasa.scale.setScalar(Math.max(0.001, 1 - abrir * 0.42));
      carcasa.visible = abrir < 0.88;
      if (cfg.colorLed) mLed.color.copy(hdr(cfg.colorLed, 2.4));
      const llenos = cfg.vramLlenos ?? 0;
      slotsMats.forEach((sm, i) => {
        const p = limitar(llenos - i);
        sm.emissiveIntensity = p * 2.4;
        sm.color.copy(color('#3a4052').lerp(color(cfg.colorActivo || colActivo), p));
        slots[i].scale.setScalar(1 + Math.sin(p * Math.PI) * 0.24);
      });
    };
  } else if (tipo === 'ram') {
    const ped = crearPedestal(0.92, 0.30, 0.44, op.etiqueta || 'RAM');
    gq.add(ped);
    for (let c = 0; c < 3; c++) {
      const x = (c - 1) * 0.27;
      const stick = caja(0.22, 0.92, 0.07, mPcb, 0.015, 2);
      stick.position.set(x, 0.78, 0);
      const oro = caja(0.18, 0.06, 0.075, mOro, 0.006, 2);
      oro.position.set(x, 0.34, 0);
      gq.add(stick, oro);
      for (let r = 0; r < 4; r++) {
        const sm = mat.brillante('#252834', { roughness: 0.3, emissive: color(colActivo), emissiveIntensity: 0 });
        const chip = caja(0.155, 0.155, 0.055, sm, 0.016, 2);
        chip.position.set(x, 0.49 + r * 0.195, 0.045);
        gq.add(chip);
        slots.push(chip);
        slotsMats.push(sm);
      }
    }
    gq.animar = (t, cfg = {}) => {
      if (cfg.colorLed) mLed.color.copy(hdr(cfg.colorLed, 2.8));
      const llenos = cfg.llenos ?? 0;
      slotsMats.forEach((sm, i) => {
        const p = limitar(llenos - i);
        sm.emissiveIntensity = p * 2.2;
        sm.color.copy(color('#252834').lerp(color(cfg.colorActivo || colActivo), p));
        slots[i].scale.setScalar(1 + Math.sin(p * Math.PI) * 0.22);
      });
    };
  } else {
    // 'ssd'
    const ped = crearPedestal(0.92, 0.30, 0.44, op.etiqueta || 'SSD');
    gq.add(ped);
    const cuerpo = caja(0.84, 0.86, 0.10, mPcb, 0.03, 3);
    cuerpo.position.set(0, 0.76, 0);
    const marco = caja(0.88, 0.90, 0.08, mChasis, 0.035, 3);
    marco.position.set(0, 0.76, -0.015);
    gq.add(marco, cuerpo);
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) {
        const sm = mat.brillante('#252834', { roughness: 0.3, emissive: color(colActivo), emissiveIntensity: 0 });
        const chip = caja(0.20, 0.20, 0.06, sm, 0.02, 2);
        chip.position.set((c - 1) * 0.24, 0.51 + r * 0.24, 0.06);
        gq.add(chip);
        slots.push(chip);
        slotsMats.push(sm);
      }
    }
    gq.animar = (t, cfg = {}) => {
      if (cfg.colorLed) mLed.color.copy(hdr(cfg.colorLed, 2.8));
      const llenos = cfg.llenos ?? 0;
      slotsMats.forEach((sm, i) => {
        const p = limitar(llenos - i);
        sm.emissiveIntensity = p * 2.2;
        sm.color.copy(color('#252834').lerp(color(cfg.colorActivo || colActivo), p));
        slots[i].scale.setScalar(1 + Math.sin(p * Math.PI) * 0.22);
      });
    };
  }

  gq.slotsWorld = () => {
    gq.updateWorldMatrix(true, true);
    return slots.map(s => s.getWorldPosition(new THREE.Vector3()));
  };
  gq.animar(0);
  return gq;
}

// cascadaBloques({origen, destinos:[{pos, tInicio, dur, arco}], color, tam}) → bloques 3D en arco parabólico
function cascadaBloques(op = {}) {
  const destinos = op.destinos || [];
  const n = Math.max(1, destinos.length);
  const tam = op.tam ?? 0.16;
  const geo = new RoundedBoxGeometry(tam, tam, tam, 2, tam * 0.18);
  const m = mat.brillante(op.color || '#a855f7', { emissive: color(op.color || '#9333ea'), emissiveIntensity: op.intensidad ?? 1.8, roughness: 0.2 });
  const im = new THREE.InstancedMesh(geo, m, n);
  im.castShadow = false; im.receiveShadow = false; im.frustumCulled = false;
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), p = new THREE.Vector3(), s = new THREE.Vector3();
  const rnd = azar(op.semilla ?? 19);
  const fases = destinos.map(() => ({ rx: (rnd() - 0.5) * 6, ry: (rnd() - 0.5) * 6, dx: (rnd() - 0.5) * 0.45 }));

  im.pintar = (t, origenOverride) => {
    const orig = vec(origenOverride || op.origen || [0, 2.2, 0]);
    for (let i = 0; i < destinos.length; i++) {
      const d = destinos[i];
      const u_ = (t - d.tInicio) / (d.dur || 0.42);
      if (u_ <= 0 || u_ >= 1.02) {
        s.set(0.0001, 0.0001, 0.0001); p.set(0, -50, 0); q.identity();
      } else {
        const k = ease.suave(limitar(u_));
        const dest = vec(d.pos);
        const arco = d.arco ?? 0.65;
        p.lerpVectors(orig, dest, k);
        p.y += Math.sin(k * Math.PI) * arco;
        p.x += Math.sin(k * Math.PI) * fases[i].dx;
        e.set(fases[i].rx * k, fases[i].ry * k, k * Math.PI * 1.4);
        q.setFromEuler(e);
        const sc = Math.sin(limitar(u_) * Math.PI) * 0.45 + 0.72;
        s.set(sc, sc, sc);
      }
      m4.compose(p, q, s);
      im.setMatrixAt(i, m4);
    }
    im.instanceMatrix.needsUpdate = true;
  };
  im.pintar(0);
  escena.add(im);
  return im;
}

// bannerCapitulo({linea1, linea2, colorCaja, tema:'oscuro'|'claro', y}) → cartel inferior de 2 líneas
function bannerCapitulo(op = {}) {
  const B = { ...op, p: 0, mostrar(p) { B.p = limitar(p); return B; } };
  banners.push(B);
  return B;
}
function pintarBannerCapitulo(B) {
  if (B.p <= 0) return;
  const k = u();
  const oscuro = (B.tema || 'oscuro') === 'oscuro';
  const y = (B.y ?? 0.805) * H;
  const eIn = ease.rebote(limitar(B.p * 1.25));
  const tam1 = (B.tam1 ?? 76) * k;
  const tam2 = (B.tam2 ?? 70) * k;
  g.save();
  g.globalAlpha = limitar(B.p * 2.2);
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  let yActual = y;
  if (B.linea1) {
    g.font = `800 ${tam1}px Inter`;
    g.letterSpacing = `${-tam1 * 0.025}px`;
    if (oscuro) { g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 16 * k; }
    g.fillStyle = B.color1 || (oscuro ? '#ffffff' : '#141418');
    g.fillText(B.linea1, W / 2, yActual + (1 - eIn) * 18 * k);
    yActual += tam1 * 1.18;
  }
  if (B.linea2) {
    g.shadowColor = 'transparent';
    g.font = `800 ${tam2}px Inter`;
    g.letterSpacing = `${-tam2 * 0.015}px`;
    const wTxt = g.measureText(B.linea2).width;
    const padX = (B.padX ?? 34) * k;
    const padY = (B.padY ?? 18) * k;
    const bw = wTxt + padX * 2;
    const bh = tam2 + padY * 2;
    g.save();
    g.translate(W / 2, yActual + (1 - eIn) * 14 * k);
    g.scale(0.84 + 0.16 * eIn, 0.84 + 0.16 * eIn);
    g.fillStyle = B.colorCaja || '#7c3aed';
    g.shadowColor = 'rgba(0,0,0,0.28)'; g.shadowBlur = 20 * k; g.shadowOffsetY = 6 * k;
    cajaRedonda(-bw / 2, -bh / 2, bw, bh, 12 * k);
    g.fill();
    g.shadowColor = 'transparent';
    g.fillStyle = B.color2 || '#ffffff';
    g.fillText(B.linea2, 0, 2 * k);
    g.restore();
  }
  g.letterSpacing = '0px';
  g.restore();
}

// ---------------------------------------------------------------------------
//  Efectos 2D de la versión 1 (solo en CPU, donde los pases de WebGL cuestan ~5×)
// ---------------------------------------------------------------------------
let lienzoBrillo = null, lienzoMedio = null, lienzoCuarto = null;
function lienzo(w, h) { const c = document.createElement('canvas'); c.width = Math.max(2, Math.round(w)); c.height = Math.max(2, Math.round(h)); return c; }
function enmascarar(gq, w, h, foco, ancho, dureza) {
  gq.globalCompositeOperation = 'destination-in';
  const gr = gq.createLinearGradient(0, 0, 0, h);
  const a = limitar(foco - ancho), b = limitar(foco + ancho * 0.7);
  gr.addColorStop(0, 'rgba(0,0,0,1)');
  gr.addColorStop(limitar(a * dureza), 'rgba(0,0,0,0.85)');
  gr.addColorStop(a, 'rgba(0,0,0,0)');
  gr.addColorStop(b, 'rgba(0,0,0,0)');
  gr.addColorStop(limitar(b + (1 - b) * (1 - dureza)), 'rgba(0,0,0,0.85)');
  gr.addColorStop(1, 'rgba(0,0,0,1)');
  gq.fillStyle = gr; gq.fillRect(0, 0, w, h);
  gq.globalCompositeOperation = 'source-over';
}
function efectosCPU() {
  const k = H / 720;
  if (P.bloom.fuerza > 0) {
    lienzoBrillo = lienzoBrillo || lienzo(W / 4, H / 4);
    const gb = lienzoBrillo.getContext('2d');
    gb.filter = 'brightness(0.8) contrast(4) saturate(1.4)';
    gb.drawImage(comp, 0, 0, lienzoBrillo.width, lienzoBrillo.height);
    gb.filter = 'none';
    g.save(); g.globalCompositeOperation = 'lighter'; g.globalAlpha = limitar(P.bloom.fuerza / 1.3);
    g.filter = `blur(${P.bloom.radio * 12 * k}px)`; g.drawImage(lienzoBrillo, 0, 0, W, H); g.restore();
  }
  const M = P.maqueta;
  if (M && M.fuerza > 0) {
    lienzoMedio = lienzoMedio || lienzo(W / 2, H / 2);
    lienzoCuarto = lienzoCuarto || lienzo(W / 4, H / 4);
    const gm = lienzoMedio.getContext('2d'), gc = lienzoCuarto.getContext('2d');
    gm.clearRect(0, 0, lienzoMedio.width, lienzoMedio.height);
    gm.filter = `blur(${2.2 * M.fuerza * k}px)`; gm.drawImage(comp, 0, 0, lienzoMedio.width, lienzoMedio.height); gm.filter = 'none';
    enmascarar(gm, lienzoMedio.width, lienzoMedio.height, M.foco, M.ancho, 0.55);
    gc.clearRect(0, 0, lienzoCuarto.width, lienzoCuarto.height);
    gc.filter = `blur(${2.6 * M.fuerza * k}px)`; gc.drawImage(comp, 0, 0, lienzoCuarto.width, lienzoCuarto.height); gc.filter = 'none';
    enmascarar(gc, lienzoCuarto.width, lienzoCuarto.height, M.foco, M.ancho * 1.8, 0.3);
    g.drawImage(lienzoMedio, 0, 0, W, H); g.drawImage(lienzoCuarto, 0, 0, W, H);
  }
}

// ---------------------------------------------------------------------------
//  Carga de la escena y captura de fotogramas (lo que llama hacer.py)
// ---------------------------------------------------------------------------
async function cargarFuentes() {
  await Promise.all(['300', '400', '500', '600', '700', '800'].map(p => document.fonts.load(`${p} 40px Inter`)));
  await document.fonts.load('40px "Archivo Black"');
  try { await document.fonts.load('italic 600 40px "Playfair Display"'); } catch (e) { /* opcional */ }
  const buf = await (await fetch('/fuentes/ArchivoBlack.ttf')).arrayBuffer();
  fuente3d = new Font(new TTFLoader().parse(buf));
}

function calidad(gpu, nivel) {
  // gpu: tarjeta gráfica (rápido) · cpu: SwiftShader (lento: se rebaja solo)
  // escala = resolución a la que se dibuja el 3D (los textos van siempre a tamaño completo)
  if (gpu) return nivel === 'boceto'
    ? { gpu: true, nivel, msaa: 4, ao: true, subfotogramas: false, pasoDof: 0.9, escala: 1, reflejo: 0.6 }
    : { gpu: true, nivel, msaa: 4, ao: true, subfotogramas: true, pasoDof: 0.5, escala: 1, reflejo: 0.6 };
  return nivel === 'boceto'
    ? { gpu: false, nivel, msaa: 0, ao: false, subfotogramas: false, pasoDof: 2.4, escala: 0.5, reflejo: 0.2 }
    : { gpu: false, nivel, msaa: 2, ao: false, subfotogramas: false, pasoDof: 2.0, escala: 0.67, reflejo: 0.25 };
}

window.cargar = async function cargar(datos) {
  await cargarFuentes();
  const mod = await import(datos.escena);
  const aj = { ...(mod.ajustes || {}) };
  const [fw, fh] = FORMATOS[datos.formato || aj.formato || '16:9'] || FORMATOS['16:9'];
  W = datos.ancho || fw; H = datos.alto || fh;
  if (datos.ancho && !datos.alto) H = Math.round(W * fh / fw);
  FPS = datos.fps || aj.fps || 30;
  Q = calidad(datos.gpu !== false && !!datos.gpu, datos.calidad || 'final');
  P = fusionar(POST_BASE, aj.post || {});
  if (aj.exposicion !== undefined && !(aj.post && aj.post.exposicion !== undefined)) P.exposicion = aj.exposicion;

  const lienzo3d = document.createElement('canvas');
  lienzo3d.width = W; lienzo3d.height = H;
  renderer = new THREE.WebGLRenderer({ canvas: lienzo3d, antialias: false, preserveDrawingBuffer: true, powerPreference: Q.gpu ? 'high-performance' : 'low-power' });
  renderer.setPixelRatio(1);
  renderer.setSize(W, H, false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  if (datos.sinSombras) renderer.shadowMap.enabled = false;
  renderer.toneMapping = THREE.NoToneMapping;          // el tone mapping lo hace el pase final
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  escena = new THREE.Scene();
  escena.background = new THREE.Color('#f2efe9');
  camara = new THREE.PerspectiveCamera(fovAdaptado(35), W / H, 0.05, 600);
  camara.position.set(0, 3, 12); camara.lookAt(0, 0, 0);
  entorno(aj.entorno ?? 0.5);
  prepararPost();

  comp = document.createElement('canvas');
  comp.width = W; comp.height = H;
  g = comp.getContext('2d');

  const ctx = {
    THREE, escena, camara, renderer, ancho: W, alto: H, vertical: H > W, u: u(), fps: FPS,
    duracion: datos.duracion || aj.duracion || 10, gpu: Q.gpu, calidad: Q.nivel,
    ease, curva, entre, mezcla, claves, limitar, azar, vec, color, hdr, numero, muelle,
    camaraPorClaves, rig, fov: fovAdaptado, base, entrada, caida,
    mat, malla, caja, cilindro, cilindroBisel, perfilBisel, esfera, toro, cono, plano, torno, tubo, extruir, grupo, sombras, instancias, textura2d,
    texturas, superficie, pegatina, etiquetaCilindro, revelar, brilloBorde,
    texto3d, letras3d, neon, neonTexto, personaje, vapor, particulas,
    luces, luzArea, practica, suelo, sueloEspejo, sombraContacto, fondo, niebla, entorno, entornoEstudio, post,
    rotulo, titulo, cifra, bannerCapitulo, puntoPantalla,
    rejillaTech, crucesEditorial, panelCruces, campoCubos, placa3d, orbeMascota, mascotaYacuruna, moduloHardware, cascadaBloques,
    RoundedBoxGeometry, BufferGeometryUtils,
    get fuente3d() { return fuente3d; },
  };
  const r = await mod.crear(THREE, ctx);
  if (typeof r === 'function') pintarEscena = r;
  else { pintarEscena = r.pintar || (() => {}); dibujar2d = r.dibujar2d || null; debajo2d = r.debajo2d || null; }
  const momentos = (r && r.momentos) || mod.momentos || aj.momentos || null;
  // compila los shaders antes del primer fotograma (si no, el primero tarda mucho)
  pintarEscena(0); escena.updateMatrixWorld(true);
  try { renderer.compile(escena, camara); } catch (e) { /* no pasa nada */ }
  const gl = renderer.getContext();
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  return {
    ancho: W, alto: H, duracion: ctx.duracion, fps: aj.fps || null, momentos,
    titulo: aj.titulo || null, webgl: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : '',
    calidad: Q,
  };
};

window.captura = function captura(t, calidadJpeg = 0.92) {
  rotulos.forEach(r => { r.p = 0; });
  titulos.forEach(T => { T.p = 0; });
  cifras.forEach(C => { C.p = 0; });
  banners.forEach(B => { B.p = 0; });
  const t0 = performance.now();
  dibujar3d(t);
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalAlpha = 1;
  g.filter = 'none';
  g.drawImage(renderer.domElement, 0, 0);
  if (!Q.gpu) efectosCPU();
  if (debajo2d) { g.save(); debajo2d(g, t); g.restore(); }
  const t1 = performance.now();
  rotulos.forEach(pintarRotulo);
  cifras.forEach(pintarCifra);
  titulos.forEach(pintarTitulo);
  banners.forEach(pintarBannerCapitulo);
  if (dibujar2d) { g.save(); dibujar2d(g, t); g.restore(); }
  const t2 = performance.now();
  const jpg = comp.toDataURL('image/jpeg', calidadJpeg).split(',')[1];
  const pf = window.perfil;
  pf.n++; pf.dibujo += t1 - t0; pf.capa += t2 - t1; pf.jpeg += performance.now() - t2;
  return jpg;
};
window.perfil = { n: 0, dibujo: 0, capa: 0, jpeg: 0 };

window.motorListo = true;
