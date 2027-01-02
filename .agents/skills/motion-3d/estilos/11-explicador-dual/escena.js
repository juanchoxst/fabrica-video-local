// 11-explicador-dual · Explicador 3D Dual con Identidad Propia (Amazónico-Tech ↔ Crema Editorial)
// Protagonista original: Delfín rosado amazónico masculino estilo Yacuruna-Tech (ctx.mascotaYacuruna).

export const ajustes = {
  titulo: 'Explicador 3D Dual — Yacuruna Tech',
  duracion: 10.0,
  formato: '9:16',
  post: {
    exposicion: 1.04,
    tonemap: 'neutro',
    bloom: { fuerza: 0.34, radio: 0.48, umbral: 1.45 },
    ao: { fuerza: 0.95, radio: 0.32 },
    dof: { apertura: 0.20, max: 14 },
    movimiento: { muestras: 8, obturador: 0.5 },
    grano: 0.022,
    vineta: 0.18,
    aberracion: 0.40,
    grado: { contraste: 1.04, saturacion: 1.06, temperatura: 0, sombras: null, luces: null, mezcla: 0 },
  },
};

export function crear(THREE, ctx) {
  const V = ctx.vertical;
  const TURQUESA = '#0d9488';
  const TURQUESA_NEON = '#2dd4bf';
  const CORAL = '#d8829a';
  const ORO = '#f59e0b';
  const VERDE = '#16a34a';
  const VERDE_NEON = '#22c55e';
  const CREMA = '#faf7f0';
  const T_CAMBIO = 5.6;

  ctx.entornoEstudio({
    fondo: '#132834',
    suelo: '#091318',
    intensidad: 0.98,
    paneles: [
      { pos: [0, 8, 3], tam: [9, 6], color: '#ffffff', fuerza: 2.8 },
      { pos: [-7, 3, 4], tam: [1.8, 9], color: '#ccfbf1', fuerza: 3.6 },
      { pos: [7, 3, 3], tam: [1.8, 9], color: '#fef3c7', fuerza: 3.4 },
      { pos: [0, 3, -8], tam: [10, 4], color: '#ffffff', fuerza: 1.6 },
    ],
  });

  function crearFondoRadial(centro, medio, borde) {
    return ctx.textura2d(512, 512, (gg, w, h) => {
      const r = gg.createRadialGradient(w * 0.5, h * 0.44, 0, w * 0.5, h * 0.44, w * 0.78);
      r.addColorStop(0, centro);
      r.addColorStop(0.48, medio);
      r.addColorStop(1, borde);
      gg.fillStyle = r; gg.fillRect(0, 0, w, h);
    });
  }
  // Paleta propia Río Profundo Amazónico Tech (adiós morado genérico!)
  const bgRio = crearFondoRadial('#103c48', '#08212b', '#030d12');
  const bgSelva = crearFondoRadial('#0f422d', '#072217', '#030c08');
  const bgCrema = new THREE.Color(CREMA);
  ctx.escena.background = bgRio;

  const lOsc = ctx.luces.producto({
    centro: [0, 1.5, 0],
    direccion: [-3, 6, 5],
    fuerzaClave: 6.0,
    fuerzaSombra: 1.35,
    recortes: [TURQUESA_NEON, ORO],
    fuerzaRecorte: 12.5,
    fuerzaTope: 3.4,
    ambiente: 0.52,
    area: 7,
  });
  const lOscFill = new THREE.DirectionalLight(ctx.color('#fff4eb'), 1.2);
  lOscFill.position.set(2.5, 4.5, 7.5);
  ctx.escena.add(lOscFill);

  const lClaro = ctx.luces.estudio({
    intensidad: 1.32,
    ambiente: 1.35,
    cielo: '#ffffff',
    tierra: CREMA,
    color: '#ffffff',
    direccion: [4.5, 9.5, 6.5],
    area: 8,
    relleno: 0.85,
    contra: 1.0,
  });

  function setModoLuces(claro) {
    Object.values(lOsc).forEach(l => { if (l) l.visible = !claro; });
    lOscFill.visible = !claro;
    Object.values(lClaro).forEach(l => { if (l) l.visible = claro; });
  }
  setModoLuces(false);

  const cubos = ctx.campoCubos({
    cantidad: 115,
    ancho: V ? 8.5 : 13.5,
    zMin: -2.2,
    zMax: -8.6,
    colores: ['#16323e', '#265363', TURQUESA],
    semilla: 37,
  });
  const PALETA_OSC = ['#16323e', '#265363', TURQUESA];
  const PALETA_CLARA = ['#f8f6ef', '#12222c', TURQUESA];
  let paletaEsClara = false;

  // -------------------------------------------------------------------------
  //  ACTO 1 (0.0 – 5.6 s): PLATÓ OSCURO RÍO PROFUNDO TECH
  // -------------------------------------------------------------------------
  const actoOscuro = new THREE.Group();
  ctx.escena.add(actoOscuro);

  const rejilla = ctx.rejillaTech({ tam: 42, paso: 0.78, color: '#14b8a6', glow: '#0d9488', opacidad: 0.80, y: 0.004 });
  const sueloOsc = ctx.suelo({ color: '#06151c', mate: false, rugosidad: 0.72, y: 0 });
  actoOscuro.add(sueloOsc);

  // Protagonista propio: Delfín Amazónico masculino estilo Yacuruna-Tech
  const yacuruna = ctx.mascotaYacuruna({
    colorPiel: CORAL,
    colorAcento: TURQUESA,
    colorNeon: TURQUESA_NEON,
    colorOro: ORO,
    escala: 1.02,
  });
  yacuruna.position.set(0, 2.26, -0.08);
  ctx.base(yacuruna);
  actoOscuro.add(yacuruna);

  const placaPeso = ctx.placa3d({
    ancho: 2.36, alto: 0.66, grosor: 0.14, radio: 0.12,
    colorFondo: '#0d3440', bordeColor: TURQUESA_NEON, bordeEmisivo: 1.4, caraEmisiva: 0.28,
    pxW: 900, pxH: 255, estadoInicial: 0,
    dibujar(gg, w, h, gb) {
      const gr = gg.createLinearGradient(0, 0, w, h);
      gr.addColorStop(0, '#0f4c5c');
      gr.addColorStop(1, '#082630');
      gg.fillStyle = gr; gg.fillRect(0, 0, w, h);
      // Emblema geométrico amazónico-tech (diamante-onda)
      gg.save();
      gg.translate(110, h / 2);
      gg.strokeStyle = '#2dd4bf';
      gg.lineWidth = 14;
      gg.beginPath();
      gg.moveTo(0, -56); gg.lineTo(56, 0); gg.lineTo(0, 56); gg.lineTo(-56, 0); gg.closePath();
      gg.stroke();
      gg.fillStyle = '#f59e0b';
      gg.beginPath(); gg.arc(0, 0, 20, 0, Math.PI * 2); gg.fill();
      gg.restore();
      gg.fillStyle = '#ffffff';
      gg.font = '800 124px Inter';
      gg.textAlign = 'left'; gg.textBaseline = 'middle';
      gg.fillText(`${ctx.numero(gb, 1)} GB`, 212, h / 2 + 6);
    },
  });
  placaPeso.position.set(0, 1.56, 0.72);
  ctx.base(placaPeso);
  actoOscuro.add(placaPeso);

  const gpu = ctx.moduloHardware('gpu', { etiqueta: 'GRÁFICA · 8 GB', colorLed: VERDE_NEON, colorActivo: TURQUESA_NEON });
  gpu.position.set(0, 0.0, 0.48); gpu.scale.setScalar(0.84); ctx.base(gpu);

  const ram = ctx.moduloHardware('ram', { etiqueta: 'RAM', colorLed: VERDE_NEON, colorActivo: TURQUESA_NEON });
  ram.position.set(-1.38, 0.0, 0.16); ram.rotation.y = 0.22; ram.scale.setScalar(0.76); ctx.base(ram);

  const ssd = ctx.moduloHardware('ssd', { etiqueta: 'SSD', colorLed: VERDE_NEON, colorActivo: TURQUESA_NEON });
  ssd.position.set(1.38, 0.0, 0.16); ssd.rotation.y = -0.22; ssd.scale.setScalar(0.76); ctx.base(ssd);

  actoOscuro.add(gpu, ram, ssd);
  ctx.sombraContacto(gpu, { radio: 1.25, opacidad: 0.55 });
  ctx.sombraContacto(ram, { radio: 0.65, opacidad: 0.45 });
  ctx.sombraContacto(ssd, { radio: 0.65, opacidad: 0.45 });

  // Emblema 3D amazónico-tech en el estallido verde
  const emblemaExito = new THREE.Group();
  const mEmb = ctx.mat.brillante(TURQUESA_NEON, { emissive: ctx.color(TURQUESA), emissiveIntensity: 0.9, roughness: 0.18 });
  const mEmbOro = ctx.mat.metal(ORO, { roughness: 0.22 });
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    const b = ctx.caja(0.34, 0.14, 0.14, i % 2 === 0 ? mEmb : mEmbOro, 0.04, 3);
    b.position.set(Math.cos(a) * 0.26, Math.sin(a) * 0.26, 0);
    b.rotation.z = a + 0.5;
    emblemaExito.add(b);
  }
  emblemaExito.position.set(0, 2.22, 0.35);
  ctx.base(emblemaExito);
  actoOscuro.add(emblemaExito);

  const destinos = [];
  gpu.slotsWorld().forEach((pos, i) => destinos.push({ pos, tInicio: 4.10 + i * 0.055, dur: 0.34, arco: 0.42 }));
  ram.slotsWorld().forEach((pos, i) => destinos.push({ pos, tInicio: 4.24 + i * 0.045, dur: 0.36, arco: 0.58 }));
  ssd.slotsWorld().forEach((pos, i) => destinos.push({ pos, tInicio: 4.30 + i * 0.050, dur: 0.36, arco: 0.58 }));
  const cascada = ctx.cascadaBloques({ origen: [0, 2.40, 0.20], destinos, color: TURQUESA_NEON, tam: 0.15, intensidad: 2.2 });

  const motas = ctx.particulas({ tipo: 'motas', cantidad: 48, centro: [0, 2.3, -2.5], zona: [8, 5, 5], colores: ['#ffffff', TURQUESA_NEON, ORO], tam: 0.028, intensidad: 2.6 });
  const confetiExito = ctx.particulas({ tipo: 'confeti', cantidad: 65, centro: [0, 2.1, 0.5], zona: [3.6, 2.4, 1.5], colores: [VERDE_NEON, TURQUESA_NEON, ORO, '#ffffff'], tam: 0.085, velocidad: 1.8 });
  actoOscuro.add(motas, confetiExito);

  // -------------------------------------------------------------------------
  //  ACTO 2 (5.6 – 10.0 s): PLATÓ CREMA EDITORIAL AMAZÓNICO
  // -------------------------------------------------------------------------
  const actoClaro = new THREE.Group();
  actoClaro.visible = false;
  ctx.escena.add(actoClaro);

  const sueloClaro = ctx.suelo({ color: CREMA, material: new THREE.MeshBasicMaterial({ color: CREMA }), y: 0 });
  const sueloSombraClaro = ctx.suelo({ tipo: 'sombra', opacidad: 0.16, y: 0.004 });
  const paredCruces = ctx.panelCruces({ ancho: 26, alto: 22, celdas: 9, brazo: 13, grosor: 4.5, fondo: CREMA, color: VERDE, colorSec: TURQUESA, opacidad: 0.48, repetirX: 3.2, repetirY: 2.8 });
  paredCruces.position.set(0, 5.2, -9.8);
  actoClaro.add(sueloClaro, sueloSombraClaro, paredCruces);

  const iconoApp = ctx.placa3d({
    tipo: 'icono', ancho: 1.54, alto: 1.54, grosor: 0.24, radio: 0.20,
    colorFondo: '#0b1820', bordeColor: TURQUESA_NEON, bordeAncho: 0.07, bordeEmisivo: 0.85,
    pxW: 640, pxH: 640,
    dibujar(gg, w, h) {
      gg.fillStyle = '#0b1820'; gg.fillRect(0, 0, w, h);
      // Emblema geométrico: silueta estilizada de onda + rombo dorado + monitor tech
      gg.strokeStyle = '#2dd4bf'; gg.lineWidth = 30; gg.lineJoin = 'round'; gg.lineCap = 'round';
      gg.beginPath(); gg.moveTo(320, 118); gg.lineTo(500, 298); gg.lineTo(320, 478); gg.lineTo(140, 298); gg.closePath(); gg.stroke();
      gg.strokeStyle = '#f59e0b'; gg.lineWidth = 22;
      gg.beginPath(); gg.moveTo(215, 310); gg.quadraticCurveTo(268, 220, 320, 295); gg.quadraticCurveTo(372, 370, 425, 280); gg.stroke();
      gg.fillStyle = '#ffffff';
      gg.beginPath(); gg.arc(320, 212, 24, 0, Math.PI * 2); gg.fill();
    },
  });
  iconoApp.position.set(0, 1.92, 0.35);
  ctx.base(iconoApp);
  actoClaro.add(iconoApp);
  const sombraIcono = ctx.sombraContacto(iconoApp, { radio: 1.05, opacidad: 0.28, alto: 3.5 });

  const tarjetaRepo = ctx.placa3d({
    tipo: 'tarjeta', ancho: 2.98, alto: 1.56, grosor: 0.14, radio: 0.12,
    colorFondo: '#fffdf7', pxW: 1120, pxH: 585,
    dibujar(gg, w, h) {
      gg.fillStyle = '#fffdf7'; gg.fillRect(0, 0, w, h);
      gg.strokeStyle = 'rgba(12,30,38,0.10)'; gg.lineWidth = 5;
      gg.beginPath(); gg.roundRect(14, 14, w - 28, h - 28, 36); gg.stroke();
      gg.fillStyle = '#0d2630';
      gg.beginPath(); gg.arc(118, 126, 54, 0, Math.PI * 2); gg.fill();
      gg.strokeStyle = '#2dd4bf'; gg.lineWidth = 10;
      gg.beginPath(); gg.moveTo(118, 92); gg.lineTo(150, 126); gg.lineTo(118, 160); gg.lineTo(86, 126); gg.closePath(); gg.stroke();
      gg.fillStyle = '#526068'; gg.font = '600 42px Inter'; gg.textAlign = 'left'; gg.textBaseline = 'alphabetic';
      gg.fillText('open-local /', 200, 108);
      gg.fillStyle = '#0c1b22'; gg.font = '800 74px Inter';
      gg.fillText('motor-ia', 200, 184);
      gg.strokeStyle = 'rgba(12,30,38,0.12)'; gg.lineWidth = 3;
      gg.beginPath(); gg.moveTo(64, 226); gg.lineTo(w - 64, 226); gg.stroke();
      gg.fillStyle = '#0c1b22'; gg.font = '700 36px Inter'; gg.fillText('★ 25,0 mil', 64, 286);
      gg.fillStyle = '#3f4f58'; gg.font = '600 36px Inter'; gg.fillText('Apache-2.0', 340, 286);
      gg.fillStyle = '#0f766e'; gg.font = '700 36px Inter'; gg.fillText('● 100 % Local', 630, 286);
    },
  });
  tarjetaRepo.position.set(0, 1.78, -0.02);
  ctx.base(tarjetaRepo);
  actoClaro.add(tarjetaRepo);

  const pildora1 = ctx.placa3d({ tipo: 'pildora', ancho: 1.38, alto: 0.44, grosor: 0.14, radio: 0.08, colorFondo: '#15803d', texto: 'GRATIS', escalaTexto: 0.56, pxW: 640, pxH: 210 });
  pildora1.position.set(-0.74, 1.34, 0.28); pildora1.rotation.z = 0.04; ctx.base(pildora1);

  const pildora2 = ctx.placa3d({ tipo: 'pildora', ancho: 1.92, alto: 0.44, grosor: 0.14, radio: 0.08, colorFondo: TURQUESA, texto: 'CÓDIGO ABIERTO', escalaTexto: 0.47, pxW: 860, pxH: 200 });
  pildora2.position.set(0.56, 1.00, 0.44); pildora2.rotation.z = -0.03; ctx.base(pildora2);

  const pildora3 = ctx.placa3d({ tipo: 'pildora', ancho: 1.58, alto: 0.42, grosor: 0.14, radio: 0.08, colorFondo: '#0e1d26', texto: 'APACHE 2.0', escalaTexto: 0.52, pxW: 720, pxH: 195 });
  pildora3.position.set(-0.62, 0.64, 0.58); pildora3.rotation.z = 0.035; ctx.base(pildora3);

  actoClaro.add(pildora1, pildora2, pildora3);
  const confetiClaro = ctx.particulas({ tipo: 'confeti', cantidad: 44, centro: [0, 2.3, 0.4], zona: [4.2, 2.5, 1.8], colores: [VERDE, TURQUESA, ORO, '#0e1d26'], tam: 0.065, velocidad: 1.1 });
  actoClaro.add(confetiClaro);

  const zBase = V ? 7.05 : 6.1;
  const cam = ctx.camaraPorClaves([
    { t: 0.0, pos: [0.0, 2.05, zBase + 0.45], mira: [0, 1.50, 0], fov: 30, apertura: 0.20 },
    { t: 1.2, pos: [0.0, 1.92, zBase], mira: [0, 1.48, 0], fov: 29, apertura: 0.20 },
    { t: 3.1, pos: [0.18, 1.85, zBase - 0.15], mira: [0, 1.46, 0], fov: 29, apertura: 0.22 },
    { t: 3.55, pos: [-0.22, 1.22, zBase - 2.65], mira: [0, 0.85, 0.45], fov: 25, apertura: 0.45, ease: 'salidaFuerte' },
    { t: 4.05, pos: [0.12, 1.38, zBase - 1.65], mira: [0, 1.08, 0.35], fov: 27, apertura: 0.32, ease: 'suave' },
    { t: 5.15, pos: [0.0, 1.72, zBase - 0.20], mira: [0, 1.28, 0.2], fov: 29, apertura: 0.22, ease: 'suave' },
    { t: 5.58, pos: [0.0, 1.76, zBase - 0.30], mira: [0, 1.34, 0.2], fov: 29, apertura: 0.22 },
    { t: 5.62, pos: [0.0, 1.95, zBase - 0.55], mira: [0, 1.68, 0], fov: 29, apertura: 0.05, ease: 'lineal' },
    { t: 7.05, pos: [0.0, 1.90, zBase - 0.72], mira: [0, 1.66, 0], fov: 28, apertura: 0.05, ease: 'suave' },
    { t: 8.60, pos: [-0.14, 1.78, zBase - 0.50], mira: [0, 1.60, 0.15], fov: 28, apertura: 0.05, ease: 'suave' },
    { t: 10.0, pos: [0.10, 1.76, zBase - 0.65], mira: [0, 1.60, 0.15], fov: 27, apertura: 0.05, ease: 'suave' },
  ], { deriva: 0.032 });

  const bn1 = ctx.bannerCapitulo({ linea1: 'IA de casi 30 GB', linea2: 'CON 8 GB DE GPU', colorCaja: TURQUESA, tema: 'oscuro', y: 0.80 });
  const bn2 = ctx.bannerCapitulo({ linea1: '', linea2: 'FUNCIONA', colorCaja: VERDE, tema: 'oscuro', y: 0.82, tam2: 88 });
  const bn3 = ctx.bannerCapitulo({ linea1: 'Motor Local', linea2: '100 % EN TU PC', colorCaja: VERDE, tema: 'claro', y: 0.80 });

  return {
    momentos: [
      { t: 0.55, nombre: 'yacuruna hablando' },
      { t: 2.55, nombre: 'contador 29,3 GB' },
      { t: 3.60, nombre: 'zoom GPU 8 GB' },
      { t: 4.55, nombre: 'radiografia + cascada' },
      { t: 5.40, nombre: 'exito verde' },
      { t: 6.50, nombre: 'plato crema emblema' },
      { t: 8.20, nombre: 'tarjeta + pildoras' },
      { t: 9.50, nombre: 'plano final' },
    ],
    pintar(t) {
      cam(t);
      const enClaro = t >= T_CAMBIO;

      actoOscuro.visible = !enClaro;
      rejilla.visible = !enClaro;
      cascada.visible = !enClaro;
      actoClaro.visible = enClaro;
      sombraIcono.visible = enClaro;
      setModoLuces(enClaro);
      ctx.post.ajustar({ vineta: enClaro ? 0.05 : 0.18, exposicion: enClaro ? 1.07 : 1.04 });

      if (enClaro !== paletaEsClara) {
        cubos.setPaleta(enClaro ? PALETA_CLARA : PALETA_OSC);
        paletaEsClara = enClaro;
      }
      cubos.pintar(t, { yBase: 0, flotar: enClaro ? 0.55 : 1.0 });

      if (!enClaro) {
        const esVerde = (t >= 3.15 && t < 4.08) || t >= 5.15;
        ctx.escena.background = esVerde ? bgSelva : bgRio;
        rejilla.setColor(esVerde ? '#22c55e' : '#14b8a6', esVerde ? '#16a34a' : '#0d9488', 0.80);

        ctx.entrada(yacuruna, t, 0.0, { desde: 'escala', dur: 0.45 });
        const sube = ctx.entre(t, 3.05, 3.45, 'suave') - ctx.entre(t, 3.95, 4.30, 'suave') * 0.55;
        const sale = ctx.entre(t, 5.05, 5.30, 'entrada');
        yacuruna.position.y += sube * 1.45 + sale * 3.0;
        const exp = t < 1.25 ? 'hablar' : (t < 3.15 ? 'esfuerzo' : 'enfoque');
        const modoB = t < 1.25 ? 'hablar' : (t < 3.15 ? 'sostener' : 'senalar');
        const hablaDemo = (t < 5.0) ? (0.45 + 0.55 * Math.abs(Math.sin(t * 14))) : 0;
        yacuruna.animar(t, { expresion: exp, brazos: modoB, habla: hablaDemo });

        const pPeso = ctx.entrada(placaPeso, t, 1.22, { desde: 'muelle', dur: 0.42, fin: 3.12, durSalida: 0.24 });
        if (pPeso > 0) {
          placaPeso.actualizar(29.3 * ctx.entre(t, 1.32, 2.75, 'salidaFuerte'));
          placaPeso.position.y += Math.sin(t * 3.2) * 0.03;
        }

        ctx.entrada(gpu, t, 0.06, { desde: 'abajo', dur: 0.48, dist: 1.2 });
        ctx.entrada(ram, t, 0.14, { desde: 'abajo', dur: 0.48, dist: 1.1 });
        ctx.entrada(ssd, t, 0.18, { desde: 'abajo', dur: 0.48, dist: 1.1 });

        const abrirGpu = ctx.entre(t, 3.88, 4.20, 'salidaFuerte') - ctx.entre(t, 5.02, 5.22, 'rebote');
        gpu.animar(t, { abrir: abrirGpu, velFan: esVerde ? 14 : 8, vramLlenos: ctx.entre(t, 4.15, 4.85, 'lineal') * 8.2, colorLed: esVerde ? VERDE_NEON : TURQUESA_NEON });
        ram.animar(t, { llenos: ctx.entre(t, 4.30, 5.02, 'lineal') * 12.2, colorLed: esVerde ? VERDE_NEON : TURQUESA_NEON });
        ssd.animar(t, { llenos: ctx.entre(t, 4.38, 5.06, 'lineal') * 9.2, colorLed: esVerde ? VERDE_NEON : TURQUESA_NEON });

        cascada.pintar(t, [0, yacuruna.position.y - 0.15, 0.25]);
        ctx.entrada(emblemaExito, t, 5.14, { desde: 'muelle', dur: 0.35 });
        emblemaExito.rotation.z = (t - 5.14) * 2.2;
        emblemaExito.position.y += Math.sin(t * 5) * 0.05;

        motas.pintar(t, 1);
        confetiExito.visible = t >= 5.12;
        if (confetiExito.visible) confetiExito.pintar(t - 5.12, ctx.entre(t, 5.12, 5.24));

        bn1.mostrar(ctx.entre(t, 0.0, 0.25) - ctx.entre(t, 5.10, 5.18));
        bn2.mostrar(ctx.entre(t, 5.16, 5.34));
      } else {
        ctx.escena.background = bgCrema;
        const tc = t - T_CAMBIO;

        ctx.entrada(iconoApp, t, T_CAMBIO, { desde: 'giro', dur: 0.65 });
        const subeIcono = ctx.entre(t, 7.02, 7.48, 'suave');
        iconoApp.position.y = ctx.mezcla(1.92, 2.98, subeIcono) + Math.sin(t * 2.4) * 0.035;
        iconoApp.scale.multiplyScalar(ctx.mezcla(1.0, 0.46, subeIcono));
        iconoApp.rotation.y += Math.sin(tc * 1.6) * 0.08;

        ctx.entrada(tarjetaRepo, t, 7.12, { desde: 'abajo', dur: 0.52, dist: 0.85 });
        tarjetaRepo.rotation.y = Math.sin(tc * 1.1) * 0.04;

        ctx.entrada(pildora1, t, 7.45, { desde: 'izquierda', dur: 0.44, dist: 1.8 });
        ctx.entrada(pildora2, t, 8.15, { desde: 'derecha', dur: 0.44, dist: 1.8 });
        ctx.entrada(pildora3, t, 8.85, { desde: 'izquierda', dur: 0.44, dist: 1.8 });

        confetiClaro.pintar(tc, ctx.entre(t, 6.2, 6.8) * 0.85);
        bn3.mostrar(ctx.entre(t, 6.15, 6.45));
      }
    },
  };
}
