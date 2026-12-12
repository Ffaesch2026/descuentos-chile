// Descuentos al mes · promo: función pura del tiempo. window.seek(t) pinta el cuadro t.
// Tiempos en beats (u) sobre la grilla de beats.json (120 bpm: 1 u = 0,5 s). Pauta: docs/shotlist.md.
import * as M from './lib/motion.js';

const { W, H, FORMAT, E, prog, lerp, clamp, springU, springKeys, SPRING, wobble, font, layout, glyph, text, fill, rrect, shake, mix } = M;

// Colores de diciembre de los carruseles (TEMAS_MES[12] en instagram/generar.py). Un acento: amarillo.
const C = { red: '#c1121f', dark: '#7f0d16', deep: '#5c0911', yellow: '#ffd166', white: '#ffffff', ink: '#2a0a0e' };
const DISPLAY = 'Display', UI = 'UI';
const S = FORMAT.safe; // 9x16: x 72..930, y 250..1490

const HITS = [
  [0, '¿Pagas', 'impact'],
  [1, 'con', 'pop', { pitch: 'A5' }],
  [2, 'tarjeta?', 'pop', { pitch: 'D6' }],
  [3.75, 'cortina', 'whoosh', { len: 0.35 }],
  [4, 'tu banco te da', 'click'],
  [4.5, '40%', 'thud'],
  [5.5, '50%', 'thud'],
  [6.5, 'pregunta', 'pop', { pitch: 'F#5' }],
  [8, 'carrusel entra', 'whoosh', { len: 0.4 }],
  [9.5, 'portada 2', 'whoosh', { len: 0.3, from: 900, to: 2600 }],
  [11, 'portada 3', 'whoosh', { len: 0.3, from: 900, to: 2600 }],
  [12.5, 'portada 4', 'whoosh', { len: 0.3, from: 900, to: 2600 }],
  [14, 'portada 5', 'whoosh', { len: 0.3, from: 900, to: 2600 }],
  [15.5, 'zoom a la tabla', 'riser', { len: 0.4 }],
  [16, 'tabla', 'sub', { len: 0.4 }],
  [17, 'columna banco', 'tick'],
  [18, 'resaltador 55%', 'pop', { pitch: 'E6' }],
  [19.5, 'resaltador 50%', 'pop', { pitch: 'A6' }],
  [21, 'contador', 'impact'],
  [21.5, 'cuenta', 'tick'], [22, 'cuenta', 'tick'],
  [22.5, '2.600', 'coins'],
  [23, 'bancos', 'blip', { pitch: 'D6' }],
  [25, 'cierre', 'impact'],
  [26, 'cuenta', 'bell', { pitch: 'D6' }],
  [27, 'botón', 'pop', { pitch: 'A5' }],
];

// ------------------------------------------------------------------ utilidades
const fade = (ctx, a, fn) => { if (a <= 0) return; ctx.save(); ctx.globalAlpha *= clamp(a); fn(); ctx.restore(); };
const logLerp = (a, b, p) => a * (b / a) ** p;

// Palabra que sube desde una máscara, letra por letra (resorte).
function rise(ctx, u, str, x, base, f, color, u0, { track = 0, stagger = 0.035, cfg = SPRING.bouncy, out = 0, outDir = -1 } = {}) {
  const L = layout(ctx, str, f, track);
  ctx.save();
  ctx.beginPath(); ctx.rect(0, base - L.asc * 1.5 - 20, W, L.asc * 1.5 + L.desc + 60); ctx.clip();
  L.glyphs.forEach((g, j) => {
    const k = springU(u, u0 + j * stagger, cfg);
    if (k <= 0) return;
    const dy = (1 - k) * (L.asc * 1.3) + outDir * out * (L.asc * 1.6) * 1;
    glyph(ctx, g.ch, x + g.cx, base + dy, f, color);
  });
  ctx.restore();
  return L;
}

// Copo de nieve de línea blanca (como la franja superior de los carruseles).
function flake(ctx, x, y, r, rot = 0, color = 'rgba(255,255,255,.55)', lw = 4) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(rot);
  ctx.strokeStyle = color; ctx.lineWidth = lw; ctx.lineCap = 'round';
  for (let i = 0; i < 6; i++) {
    ctx.rotate(Math.PI / 3);
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(0, -r);
    ctx.moveTo(0, -r * 0.55); ctx.lineTo(-r * 0.25, -r * 0.78);
    ctx.moveTo(0, -r * 0.55); ctx.lineTo(r * 0.25, -r * 0.78);
    ctx.stroke();
  }
  ctx.restore();
}
function flakeRow(ctx, u, y, alpha = 1) {
  fade(ctx, alpha, () => {
    for (let i = 0; i < 9; i++) {
      const x = 60 + i * 120;
      flake(ctx, x, y + (i % 2) * 10, 20, u * 0.15 + i, 'rgba(255,255,255,.42)', 3.5);
    }
  });
}

// Esfera navideña de línea blanca colgando de un hilo, con vaivén.
function bauble(ctx, x, top, len, r, swing) {
  ctx.save(); ctx.translate(x, top); ctx.rotate(swing);
  ctx.strokeStyle = 'rgba(255,255,255,.85)'; ctx.lineWidth = 4; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(0, len); ctx.stroke();
  rrect(ctx, -r * 0.28, len, r * 0.56, r * 0.32, 4); ctx.stroke();
  ctx.beginPath(); ctx.arc(0, len + r * 0.32 + r, r, 0, Math.PI * 2); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(-r * 0.92, len + r * 0.32 + r * 0.75);
  ctx.quadraticCurveTo(0, len + r * 0.32 + r * 1.05, r * 0.92, len + r * 0.32 + r * 0.75); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(-r * 0.92, len + r * 0.32 + r * 1.25);
  ctx.quadraticCurveTo(0, len + r * 0.32 + r * 1.55, r * 0.92, len + r * 0.32 + r * 1.25); ctx.stroke();
  ctx.restore();
}

// ------------------------------------------------------------------ T1 gancho  (u 0..4)
function shotHook(ctx, u) {
  fill(ctx, C.red);
  flakeRow(ctx, u, 120);
  ctx.save();
  shake(ctx, u, 0, 10);
  const f1 = font(168, 800, DISPLAY), f2 = font(250, 800, DISPLAY);
  const out = E.inBack(prog(u, 3.55, 3.95), 1.6);
  const y1 = 800, y2 = 1060;
  ctx.save(); ctx.translate(0, -out * 900);
  rise(ctx, u, '¿Pagas', S.x, y1, f1, C.white, -0.3, { track: -5 });
  const Lp = layout(ctx, '¿Pagas ', f1, -5);
  rise(ctx, u, 'con', S.x + Lp.width + 10, y1, f1, C.white, 1, { track: -5 });
  // "tarjeta?" en amarillo, con un pequeño squash al caer
  const q = 0.05 * wobble(u - 2.15, 2.4, 5);
  ctx.save(); ctx.translate(S.x, y2); ctx.scale(1 + q, 1 - q); ctx.translate(-S.x, -y2);
  rise(ctx, u, 'tarjeta?', S.x - 6, y2, f2, C.yellow, 2, { track: -9, stagger: 0.03 });
  ctx.restore();
  // subrayado que se dibuja bajo "tarjeta"
  const ul = E.outCubic(prog(u, 2.6, 3.2));
  if (ul > 0) { ctx.fillStyle = C.white; rrect(ctx, S.x, y2 + 52, 735 * ul, 16, 8); ctx.fill(); }
  ctx.restore();
  ctx.restore();
  // cortina oscura que sube y trae la toma 2
  const c = E.inOutCubic(prog(u, 3.6, 4));
  if (c > 0) { ctx.fillStyle = C.dark; ctx.fillRect(0, H * (1 - c), W, H * c + 2); }
}

// ------------------------------------------------------------------ T2 promesa  (u 4..8)
function stamp(ctx, u, u0, str, x, y, size, color, rot) {
  const p = prog(u, u0 - 0.35, u0);
  if (p <= 0) return;
  const s = p < 1 ? lerp(2.4, 1, E.inQuad(p)) : 1 + 0.06 * wobble(u - u0, 2.6, 6);
  const f = font(size, 800, DISPLAY);
  ctx.save(); ctx.translate(x, y); ctx.rotate(rot); ctx.scale(s, s);
  ctx.globalAlpha = clamp(p * 2);
  text(ctx, str, 0, 0, f, color, 'center', -size * 0.03);
  ctx.restore();
}
function shotPromise(ctx, u) {
  fill(ctx, C.dark);
  const out = E.inBack(prog(u, 7.55, 8), 1.4);
  ctx.save(); ctx.translate(0, -out * 1500);
  shake(ctx, u, 4.5, 16); shake(ctx, u, 5.5, 16, 7);
  rise(ctx, u, 'Tu banco te da', S.x, 520, font(92, 800, DISPLAY), C.white, 3.72, { track: -2, stagger: 0.02, cfg: SPRING.snappy });
  stamp(ctx, u, 4.5, '40%', 395, 880, 330, C.yellow, -0.07);
  stamp(ctx, u, 5.5, '50%', 640, 1190, 330, C.white, 0.06);
  rise(ctx, u, '¿Los estás', S.x, 1380, font(84, 800, DISPLAY), C.yellow, 6.3, { track: -2, stagger: 0.02, cfg: SPRING.snappy });
  rise(ctx, u, 'aprovechando?', S.x, 1470, font(84, 800, DISPLAY), C.yellow, 6.42, { track: -2, stagger: 0.02, cfg: SPRING.snappy });
  ctx.restore();
}

// ------------------------------------------------------------------ T3 carruseles  (u 8..16)
const COVERS = ['cafe', 'comb', 'entr', 'farm', 'rest'];
const CARD_W = 820, CARD_H = CARD_W * 1350 / 1080, GAP = 70;
const CARD_CY = 860;
function carouselIndex(u) {
  return springKeys(u, [[0, -1.35], [7.35, -1.35], [7.6, 0], [9.5, 1], [11, 2], [12.5, 3], [14, 4]], SPRING.snappy);
}
function drawCard(ctx, img, cx, cy, w, rot = 0, radius = 26) {
  const h = w * img.height / img.width;
  ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
  ctx.shadowColor = 'rgba(40,0,6,.45)'; ctx.shadowBlur = 50; ctx.shadowOffsetY = 24;
  rrect(ctx, -w / 2, -h / 2, w, h, radius); ctx.fillStyle = '#000'; ctx.fill();
  ctx.shadowColor = 'transparent';
  ctx.save(); rrect(ctx, -w / 2, -h / 2, w, h, radius); ctx.clip();
  ctx.drawImage(img, -w / 2, -h / 2, w, h);
  ctx.restore();
  ctx.restore();
}
function shotCarousel(ctx, u, IMG) {
  // el fondo rojo sube desde abajo detrás de las tarjetas (antes de u 8 la toma 2 sigue debajo)
  if (u >= 8) fill(ctx, C.dark);
  const bg = E.outCubic(prog(u, 7.6, 8.3));
  ctx.fillStyle = C.red; ctx.fillRect(0, H * (1 - bg), W, H * bg + 2);
  flakeRow(ctx, u, 120, bg);
  const p = carouselIndex(u);
  const vel = (carouselIndex(u + 0.05) - p) / 0.05;
  const zoomP = E.inOutCubic(prog(u, 15, 16));
  COVERS.forEach((k, i) => {
    const d = i - p;
    if (Math.abs(d) > 1.6) return;
    const img = IMG[k]; if (!img) return;
    if (i === 4 && zoomP > 0) return; // la última la dibuja el zoom a la tabla
    const cx = W / 2 + d * (CARD_W + GAP);
    drawCard(ctx, img, cx, CARD_CY, CARD_W * (1 - 0.06 * Math.min(1, Math.abs(d))), -0.025 * vel);
  });
  // rótulo y puntitos tipo carrusel de Instagram
  fade(ctx, (1 - zoomP) * E.outCubic(prog(u, 8.3, 9)), () => {
    text(ctx, 'Un carrusel por rubro, cada mes', W / 2, 1460, font(50, 700, UI), C.white, 'center');
    for (let i = 0; i < 5; i++) {
      const a = clamp(1 - Math.abs(i - p));
      ctx.fillStyle = mix('#e8a0a6', C.white, a);
      ctx.beginPath(); ctx.arc(W / 2 + (i - 2) * 34, 1365, 8 + 3 * a, 0, Math.PI * 2); ctx.fill();
    }
  });
  if (zoomP > 0) drawTable(ctx, u, IMG);
}

// ------------------------------------------------------------------ T4 la tabla por dentro  (u 15..22)
// Cámara: el punto f (px de la imagen) queda en el ancla A de la pantalla, con escala s.
const ANCHOR = [W / 2, 900];
function camera(u) {
  const s0 = CARD_W / 1080;
  const start = [540, 675 + (ANCHOR[1] - CARD_CY) / s0, Math.log(s0)];
  const keys = [
    [0, start], [15, start],
    [16, [540, 640, Math.log(1.0)]],
    [17, [292, 430, Math.log(1.95)]],
    [18, [292, 610, Math.log(1.95)]],
    [19.4, [790, 560, Math.log(1.95)]],
    [20.4, [540, 640, Math.log(0.82)]],
  ];
  // de la tarjeta a pantalla completa: dolly suave; después, resortes entre filas
  let v;
  if (u < 16) {
    const p = E.inOutCubic(prog(u, 15, 16));
    v = start.map((a, i) => lerp(a, keys[2][1][i], p));
  } else v = springKeys(u, keys.slice(2).map(([k, val], i) => [i === 0 ? 0 : k, val]), SPRING.gentle);
  return { fx: v[0], fy: v[1], s: Math.exp(v[2]) };
}
const toScreen = (cam, px, py) => [ANCHOR[0] + (px - cam.fx) * cam.s, ANCHOR[1] + (py - cam.fy) * cam.s];
function highlight(ctx, cam, u, u0, [x, y, w, h]) {
  const p = E.outCubic(prog(u, u0, u0 + 0.5));
  if (p <= 0) return;
  const [sx, sy] = toScreen(cam, x, y);
  ctx.save();
  ctx.globalCompositeOperation = 'multiply';
  ctx.fillStyle = C.yellow;
  rrect(ctx, sx, sy, w * cam.s * p, h * cam.s, 10); ctx.fill();
  ctx.restore();
  ctx.save();
  ctx.strokeStyle = C.yellow; ctx.lineWidth = 7;
  rrect(ctx, sx - 6, sy - 6, w * cam.s * p + 12, h * cam.s + 12, 14); ctx.stroke();
  ctx.restore();
}
function drawTable(ctx, u, IMG) {
  const cam = camera(u);
  const out = E.inBack(prog(u, 20.6, 21.1), 1.3);
  ctx.save(); ctx.translate(0, -out * 1700);
  const [x0, y0] = toScreen(cam, 0, 0);
  const w = 1080 * cam.s, h = 1350 * cam.s;
  const r = lerp(26, 0, prog(cam.s, 0.72, 1));
  ctx.save();
  ctx.shadowColor = 'rgba(40,0,6,.45)'; ctx.shadowBlur = 50; ctx.shadowOffsetY = 24;
  rrect(ctx, x0, y0, w, h, r); ctx.fillStyle = C.red; ctx.fill();
  ctx.restore();
  ctx.save(); rrect(ctx, x0, y0, w, h, r); ctx.clip();
  // la portada se funde en la tabla mientras la cámara entra (misma diagramación 1080×1350)
  const mixP = E.inOutCubic(prog(u, 15.3, 15.9));
  if (IMG.rest && mixP < 1) ctx.drawImage(IMG.rest, x0, y0, w, h);
  if (IMG.tabla && mixP > 0) fade(ctx, mixP, () => ctx.drawImage(IMG.tabla, x0, y0, w, h));
  ctx.restore();
  // la mejor fila de cada banco
  highlight(ctx, cam, u, 18, [54, 574, 473, 46]);   // Viña Undurraga 55% · Banco de Chile
  highlight(ctx, cam, u, 19.5, [553, 528, 474, 46]);  // Vinolia 50% · Santander
  ctx.restore();
  // rótulo superior
  const lp = springU(u, 16.4, SPRING.snappy) * (1 - out);
  if (lp > 0.01) {
    const f = font(46, 700, UI);
    const L = layout(ctx, 'Los mejores de cada banco, por día', f);
    const bw = L.width + 64, bx = (W - bw) / 2, by = 270 - (1 - lp) * 60;
    ctx.save(); ctx.globalAlpha = clamp(lp);
    ctx.shadowColor = 'rgba(0,0,0,.35)'; ctx.shadowBlur = 30; ctx.shadowOffsetY = 10;
    rrect(ctx, bx, by, bw, 92, 46); ctx.fillStyle = C.ink; ctx.fill();
    ctx.shadowColor = 'transparent';
    text(ctx, 'Los mejores de cada banco, por día', W / 2, by + 62, f, C.white, 'center');
    ctx.restore();
  }
}
function shotTable(ctx, u, IMG) {
  fill(ctx, C.red);
  flakeRow(ctx, u, 120);
  drawTable(ctx, u, IMG);
}

// ------------------------------------------------------------------ T5 escala  (u 21.5..25)
const BANKS = ['Banco de Chile', 'BCI', 'Falabella', 'Scotiabank', 'Santander', 'Itaú', 'Ripley',
  'BICE', 'Security', 'BancoEstado', 'Cencosud', 'Tenpo', 'MACH', 'Spin'];
function pillLayout(ctx) {
  const f = font(40, 600, UI), rows = [];
  let x = 0, row = [];
  for (const b of BANKS) {
    const w = layout(ctx, b, f).width + 52;
    if (x + w > S.w && row.length) { rows.push(row); row = []; x = 0; }
    row.push({ b, w, x }); x += w + 16;
  }
  rows.push(row);
  return { f, rows };
}
function shotScale(ctx, u) {
  fill(ctx, C.red);
  flakeRow(ctx, u, 120);
  const out = E.inBack(prog(u, 24.6, 25), 1.4);
  ctx.save(); ctx.translate(-out * 1300, 0);
  // contador
  const n = Math.round(2600 * E.outExpo(prog(u, 21, 22.5)));
  const numStr = '+' + n.toLocaleString('es-CL');
  const kN = springU(u, 20.75, SPRING.snappy);
  const pop = 1 + 0.07 * wobble(u - 22.5, 2.6, 6);
  ctx.save(); ctx.translate(S.x, 700 + (1 - kN) * 500); ctx.scale(pop, pop);
  text(ctx, numStr, 0, 0, font(250, 800, DISPLAY), u >= 22.5 ? C.yellow : C.white, 'left', -8);
  ctx.restore();
  rise(ctx, u, 'descuentos con tarjeta', S.x, 815, font(72, 800, DISPLAY), C.white, 21.1, { track: -1, stagger: 0.015, cfg: SPRING.snappy });
  rise(ctx, u, 'este mes', S.x, 900, font(72, 800, DISPLAY), C.white, 21.3, { track: -1, stagger: 0.015, cfg: SPRING.snappy });
  // 14 bancos y tarjetas
  rise(ctx, u, '14 bancos y tarjetas', S.x, 1070, font(60, 700, UI), C.yellow, 22.8, { stagger: 0.012, cfg: SPRING.snappy });
  const { f, rows } = pillLayout(ctx);
  let i = 0;
  rows.forEach((row, r) => row.forEach((p) => {
    const k = springU(u, 22.85 + i * 0.04, SPRING.bouncy); i++;
    if (k <= 0) return;
    const y = 1115 + r * 86 - (1 - k) * 120;
    ctx.save(); ctx.globalAlpha = clamp(k * 1.5);
    rrect(ctx, S.x + p.x, y, p.w, 68, 34);
    ctx.fillStyle = 'rgba(255,255,255,.1)'; ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,.75)'; ctx.lineWidth = 3; ctx.stroke();
    text(ctx, p.b, S.x + p.x + p.w / 2, y + 47, f, C.white, 'center');
    ctx.restore();
  }));
  ctx.restore();
}

// ------------------------------------------------------------------ T6 cierre  (u 25..30)
function shotEnd(ctx, u) {
  const inP = E.outCubic(prog(u, 24.6, 25.1));
  // el cierre entra desde la derecha, empujando la toma anterior
  ctx.save(); ctx.translate((1 - inP) * W, 0);
  fill(ctx, C.red);
  flakeRow(ctx, u, 120);
  // esferas colgando (dibujos de línea blanca de diciembre)
  [[150, 0, 150, 34, 0], [300, 0, 250, 44, 1.3], [820, 0, 190, 38, 2.1], [930, 0, 110, 28, 0.6]].forEach(([x, , len, r, ph]) => {
    const drop = springU(u, 25 + ph * 0.1, SPRING.wobbly);
    const sw = 0.05 * Math.sin(u * 1.4 + ph) + 0.25 * wobble(u - 25 - ph * 0.1, 0.9, 1.2);
    bauble(ctx, x, 180, len * drop, r, sw);
  });
  const kick = E.outCubic(prog(u, 24.9, 25.3));
  fade(ctx, kick, () => text(ctx, 'DESCUENTOS CON TARJETA', S.x, 800 + (1 - kick) * 20, font(40, 700, UI), C.yellow, 'left', 5));
  const hs = M.fitSize(ctx, '@descuentosalmes', 800, DISPLAY, S.w + 40, 140, -0.03);
  const f = font(hs, 800, DISPLAY);
  rise(ctx, u, '@descuentosalmes', S.x - 4, 925, f, C.white, 24.8, { track: -0.03 * hs, stagger: 0.02 });
  rise(ctx, u, 'Cada mes, por rubro.', S.x, 1035, font(64, 600, DISPLAY), C.white, 25.8, { stagger: 0.012, cfg: SPRING.snappy });
  // botón amarillo como "Desliza →" de las portadas
  const b = springU(u, 26.8, SPRING.bouncy);
  if (b > 0) {
    const bf = font(50, 700, UI), label = 'Síguenos y guarda el tuyo';
    const L = layout(ctx, label, bf);
    const bw = L.width + 80, bh = 104, bx = S.x, by = 1100;
    ctx.save(); ctx.translate(bx + bw / 2, by + bh / 2); ctx.scale(b, b);
    rrect(ctx, -bw / 2, -bh / 2, bw, bh, bh / 2); ctx.fillStyle = C.yellow; ctx.fill();
    text(ctx, label, 0, 17, bf, C.ink, 'center');
    ctx.restore();
  }
  fade(ctx, E.outCubic(prog(u, 27.5, 28)), () => text(ctx, 'Diciembre 2026 · Revisa condiciones en tu banco', S.x, 1420, font(34, 500, UI), 'rgba(255,255,255,.8)'));
  ctx.restore();
}

M.film({
  fonts: [font(100, 800, DISPLAY), font(60, 600, DISPLAY), font(40, 500, UI), font(40, 600, UI), font(40, 700, UI)],
  images: {
    cafe: 'assets/shots/cafe_cover.jpg', comb: 'assets/shots/comb_cover.jpg', entr: 'assets/shots/entr_cover.jpg',
    farm: 'assets/shots/farm_cover.jpg', rest: 'assets/shots/rest_cover.jpg', tabla: 'assets/shots/rest_tabla.jpg',
  },
  hits: HITS,
  draw(ctx, u, t, IMG) {
    if (u < 4) shotHook(ctx, u);
    else if (u < 8) { shotPromise(ctx, u); if (u > 7.55) shotCarousel(ctx, u, IMG); }
    else if (u < 16) shotCarousel(ctx, u, IMG);
    else if (u < 20.6) shotTable(ctx, u, IMG);
    else if (u < 24.6) { shotScale(ctx, u); if (u < 21.1) drawTable(ctx, u, IMG); }
    else { shotScale(ctx, u); shotEnd(ctx, u); }
  },
});
