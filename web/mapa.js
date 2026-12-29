"use strict";
// Mapa por comuna. Lee los mismos datos que la web principal (data/descuentos.json) y los
// límites de data/comunas.json (ver scripts/generar-comunas.py). Al elegir una comuna se abre el mapa de calles
// (MapLibre + OpenFreeMap) con un pin por local, de data/locales.json (ver scraper/locales.py). Rubros y bancos: mismo orden que app.js.
const DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const DIAS_L = ["los lunes", "los martes", "los miércoles", "los jueves", "los viernes", "los sábados", "los domingos"];
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const RUBROS = {
  restaurantes: "Restaurantes", cafeterias: "Cafeterías y heladerías", supermercados: "Supermercados",
  combustible: "Combustible", farmacias: "Salud y farmacias", belleza: "Belleza y bienestar", deporte: "Deporte",
  viajes: "Viajes y transporte", entretencion: "Entretención", vestuario: "Vestuario y hogar", delivery: "Delivery", otros: "Otros",
};
const BANCOS = {
  bancochile: ["Banco de Chile", "BCh", "#1b3f8b"], santander: ["Santander", "S", "#c8102e"], bci: ["BCI", "bci", "#2f2f2f"],
  bancoestado: ["BancoEstado", "BE", "#b84a00"], scotiabank: ["Scotiabank", "Sc", "#b01d2b"], itau: ["Itaú", "it", "#b84e00"],
  falabella: ["Banco Falabella", "CMR", "#2f7522"], ripley: ["Banco Ripley", "R", "#5b2a86"], cencosud: ["Tarjeta Cencosud", "Cn", "#0068b3"],
  security: ["Banco Security", "Se", "#6d1f6b"], tenpo: ["Tenpo", "T", "#007a64"], mach: ["MACH", "M", "#6c2bd9"],
  bice: ["Banco BICE", "BICE", "#0a2d6e"], spin: ["Tarjeta Spin (Cruz Verde)", "Sp", "#7449d1"],
};
const TIPOS = { credito: "Crédito", debito: "Débito", prepago: "Prepago" };
// Encuadre inicial [lon oeste, lat sur, lon este, lat norte]: el Gran Santiago, y Valparaíso sin sus islas lejanas
const ENCUADRE = { RM: [-70.85, -33.64, -70.47, -33.3], VS: [-71.75, -33.98, -69.95, -31.98] };
const POR_PAGINA = 30;

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ls = { get(k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
const ahora = new Date();
const HOY = (ahora.getDay() + 6) % 7;
const FECHA = `${ahora.getFullYear()}-${String(ahora.getMonth() + 1).padStart(2, "0")}-${String(ahora.getDate()).padStart(2, "0")}`;
const plural = (n) => `${n} ${n === 1 ? "descuento" : "descuentos"}`;

let DATOS = [], REGIONES = [], GEO = {}, PINES = {}, LOGOS = {}, BINFO = {};
let formas = []; // comunas de la región dibujada: {n, anillos (lon/lat), el, cx, cy, caja}
let ver = { x: 0, y: 0, w: 1 }, base = null, kx = 1;
const st = { reg: ls.get("mapaReg", "RM"), com: "", rubro: "restaurantes", dia: HOY, bancos: new Set(), n: POR_PAGINA };

const banco = (id) => BANCOS[id] || [BINFO[id]?.nombre || id, id.slice(0, 2), "#555"];
const logo = (id) => LOGOS[id] ? `<span class="logo sm hasimg"><img src="logos/${esc(LOGOS[id])}" alt=""></span>`
  : `<span class="logo sm" style="--bc:${banco(id)[2]}">${esc(banco(id)[1])}</span>`;
const region = () => REGIONES.find((r) => r.id === st.reg);

// ---------- Filtros ----------
const pasa = (d, dia = st.dia) => (dia === null || d.dias.includes(dia)) && (!st.rubro || d.rubro === st.rubro)
  && (!st.bancos.size || st.bancos.has(d.banco));
// En qué parte de la región vale: sus comunas, toda la región ("region") o todo Chile u online ("chile")
function alcance(d) {
  if (!(d.regiones || []).length) return "chile";
  if (!d.regiones.includes(st.reg)) return null;
  const cs = (d.comunas || []).filter((c) => region().comunas.includes(c));
  return cs.length ? cs : "region";
}

// ---------- Mapa ----------
// x = longitud corregida por latitud, y = latitud invertida (en diezmilésimas de grado)
function dibujar() {
  const geo = GEO[st.reg] || {};
  const lats = Object.values(geo).flat().map((a) => a[1] / 1e4);
  kx = Math.cos((lats.reduce((a, b) => a + b, 0) / (lats.length || 1)) * Math.PI / 180);
  formas = Object.entries(geo).map(([n, anillos]) => {
    let p = "", mayor = null, caja = [1 / 0, 1 / 0, -1 / 0, -1 / 0];
    const abs = anillos.map((a) => {
      const pts = []; let x = 0, y = 0, area = 0, cx = 0, cy = 0;
      for (let i = 0; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; pts.push([x * kx, -y]); }
      p += "M" + pts.map((q) => q[0].toFixed(0) + " " + q[1].toFixed(0)).join("L") + "Z";
      const [ox, oy] = pts[0];
      pts.forEach((q, i) => {
        const r = pts[(i + 1) % pts.length], c = (q[0] - ox) * (r[1] - oy) - (r[0] - ox) * (q[1] - oy);
        area += c; cx += (q[0] + r[0] - 2 * ox) * c; cy += (q[1] + r[1] - 2 * oy) * c;
      });
      const m = { a: Math.abs(area), cx: ox + cx / (3 * area || 1), cy: oy + cy / (3 * area || 1), pts };
      if (!mayor || m.a > mayor.a) mayor = m;
      return pts;
    });
    mayor.pts.forEach(([x, y]) => { caja = [Math.min(caja[0], x), Math.min(caja[1], y), Math.max(caja[2], x), Math.max(caja[3], y)]; });
    return { n, p, anillos: abs, cx: mayor.cx, cy: mayor.cy, caja };
  });
  $("#formas").innerHTML = formas.map((f) => `<path class="com" data-c="${esc(f.n)}" fill-rule="evenodd" d="${f.p}"><title></title></path>`).join("");
  [...$("#formas").children].forEach((el, i) => { formas[i].el = el; });
  const e = ENCUADRE[st.reg];
  const c = e ? [e[0] * 1e4 * kx, -e[3] * 1e4, e[2] * 1e4 * kx, -e[1] * 1e4]
    : formas.reduce((a, f) => [Math.min(a[0], f.caja[0]), Math.min(a[1], f.caja[1]), Math.max(a[2], f.caja[2]), Math.max(a[3], f.caja[3])], [1 / 0, 1 / 0, -1 / 0, -1 / 0]);
  base = c;
  encuadrar(c);
}
const tam = () => { const r = $("#lienzo").getBoundingClientRect(); return [r.width || 1, r.height || 1]; };
const ajuste = (c, m = 1.06) => { const [w, h] = tam(); return Math.max(c[2] - c[0], (c[3] - c[1]) * w / h) * m; };
function encuadrar(c, m) {
  const [w, h] = tam(), a = ajuste(c, m);
  ver = { w: a, x: (c[0] + c[2]) / 2 - a / 2, y: (c[1] + c[3]) / 2 - a * h / w / 2 };
  aplicarVista();
}
function dentro(anillos, x, y) {
  let ok = false;
  for (const p of anillos) for (let i = 0, j = p.length - 1; i < p.length; j = i++)
    if ((p[i][1] > y) !== (p[j][1] > y) && x < (p[j][0] - p[i][0]) * (y - p[i][1]) / (p[j][1] - p[i][1]) + p[i][0]) ok = !ok;
  return ok;
}
function aplicarVista() {
  const [w, h] = tam(), alto = ver.w * h / w;
  $("#svg").setAttribute("viewBox", `${ver.x} ${ver.y} ${ver.w} ${alto}`);
  $("#lienzo").classList.toggle("cerca", !!base && ver.w < ajuste(base) * 0.95);
  globos();
}
function zoom(f, px, py) {
  const [w, h] = tam(), minimo = ajuste(base) / 40, maximo = ajuste(base) * 4;
  if (px === undefined) { px = w / 2; py = h / 2; }
  const nw = Math.max(minimo, Math.min(maximo, ver.w / f)), d = (ver.w - nw) / w;
  ver.x += px * d; ver.y += py * d; ver.w = nw;
  aplicarVista();
}
let cuenta = new Map();
function pintar() {
  const max = Math.max(0, ...cuenta.values());
  // Tramos según el máximo de la región, para que se distingan también con pocos descuentos
  const cortes = max <= 4 ? [1, 2, 3, 4].slice(0, max) : [1, Math.max(2, Math.ceil(max * .1)), Math.max(3, Math.ceil(max * .3)), Math.max(4, Math.ceil(max * .6))];
  for (const f of formas) {
    const n = cuenta.get(f.n) || 0, nivel = cortes.filter((c) => n >= c).length;
    f.el.setAttribute("class", `com n${nivel}${f.n === st.com ? " sel" : ""}`);
    f.el.firstChild.textContent = `${f.n}: ${plural(n)}`;
  }
  const s = formas.find((f) => f.n === st.com);
  if (s) $("#formas").append(s.el); // el borde de la elegida queda encima
  $("#leyenda").innerHTML = max ? "Descuentos por comuna:" + cortes.map((c, i) => {
    const hasta = i + 1 < cortes.length ? cortes[i + 1] - 1 : max;
    return `<span><i class="sw n${i + 1}"></i>${c === hasta ? c : c + "–" + hasta}</span>`;
  }).join("") : "Ninguna comuna de esta región tiene descuentos con estos filtros.";
  globos();
}
// Ancho en pantalla de cada nombre; los largos van en dos líneas
const medidor = document.createElement("canvas").getContext("2d");
const nombres = new Map();
const CORRER = [[0, 0], ...[8, 16, 24].flatMap((d) => [[0, d], [0, -d], [d, 0], [-d, 0], [d, d], [-d, d], [d, -d], [-d, -d]])];
function nombre(n) {
  if (nombres.has(n)) return nombres.get(n);
  medidor.font = '600 13px "Instrument Sans", "Segoe UI", system-ui, sans-serif';
  let ls = [n]; const p = n.split(" ");
  if (n.length > 11 && p.length > 1) {
    const cortes = p.slice(1).map((_, i) => [p.slice(0, i + 1).join(" "), p.slice(i + 1).join(" ")]);
    ls = cortes.reduce((a, b) => Math.max(...b.map((x) => x.length)) < Math.max(...a.map((x) => x.length)) ? b : a);
  }
  const r = { html: ls.map(esc).join("<br>"), w: Math.max(...ls.map((l) => medidor.measureText(l).width)) + 12, h: ls.length * 15 + 2 };
  nombres.set(n, r); return r;
}
document.fonts?.ready.then(() => { nombres.clear(); if (base) globos(); });
// Las comunas con más descuentos van primero, con su nombre; luego los demás números (corridos dentro de su
// comuna si hace falta) y al final los nombres que quepan sin tapar nada
function globos() {
  const [w, h] = tam(), k = ver.w / w, alto = k * h, puestos = [[w - 60, 0, w, 110]], numeros = [], pendientes = []; // los botones de zoom
  const libre = (b) => !puestos.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
  const orden = formas.map((f) => ({ f, n: cuenta.get(f.n) || 0 })).filter((o) => o.n || o.f.n === st.com)
    .sort((a, b) => (b.f.n === st.com) - (a.f.n === st.com) || b.n - a.n);
  let out = "";
  const rotular = ({ f, sx, sy }) => {
    const t = nombre(f.n), x = Math.max(t.w / 2 + 3, Math.min(w - t.w / 2 - 3, sx)); // sin cortarse en el borde
    if (Math.abs(x - sx) > 24) return;
    for (const y of [sy + 13 + t.h / 2, sy - 13 - t.h / 2]) {
      const caja = [x - t.w / 2, y - t.h / 2, x + t.w / 2, y + t.h / 2];
      if (caja[1] < 2 || caja[3] > h - 2 || !libre(caja)) continue;
      puestos.push(caja);
      out += `<span${f.n === st.com ? ' class="sel"' : ""} style="left:${x.toFixed(1)}px;top:${y.toFixed(1)}px">${t.html}</span>`;
      return;
    }
  };
  for (const { f, n } of orden) {
    const c = f.caja;
    if (c[2] < ver.x || c[0] > ver.x + ver.w || c[3] < ver.y || c[1] > ver.y + alto) continue;
    let x = f.cx, y = f.cy; const m = 16 * k;
    if (x < ver.x + m || x > ver.x + ver.w - m || y < ver.y + m || y > ver.y + alto - m) {
      // El centro queda fuera de la pantalla: usar el centro de la parte visible
      const v = [];
      for (let i = 1; i < 16; i++) for (let j = 1; j < 16; j++) {
        const q = [ver.x + ver.w * i / 16, ver.y + alto * j / 16];
        if (dentro(f.anillos, q[0], q[1])) v.push(q);
      }
      if (v.length < 3) continue;
      const mx = v.reduce((a, q) => a + q[0], 0) / v.length, my = v.reduce((a, q) => a + q[1], 0) / v.length;
      [x, y] = v.reduce((a, q) => Math.hypot(q[0] - mx, q[1] - my) < Math.hypot(a[0] - mx, a[1] - my) ? q : a);
    }
    const ox = (x - ver.x) / k, oy = (y - ver.y) / k, r = n > 99 ? 17 : 12;
    for (const [dx, dy] of CORRER) {
      const sx = ox + dx, sy = oy + dy, caja = [sx - r, sy - 12, sx + r, sy + 12];
      if (!libre(caja) || ((dx || dy) && !dentro(f.anillos, x + dx * k, y + dy * k))) continue;
      puestos.push(caja);
      out += `<b style="left:${sx.toFixed(1)}px;top:${sy.toFixed(1)}px;width:${r * 2}px">${n}</b>`;
      numeros.length < 4 ? rotular({ f, sx, sy }) : pendientes.push({ f, sx, sy });
      numeros.push(f.n);
      break;
    }
  }
  pendientes.forEach(rotular);
  $("#globos").innerHTML = out;
}

// Arrastrar, pellizcar y rueda
const dedos = new Map(); let movio = 0;
const svg = $("#svg");
svg.addEventListener("pointerdown", (e) => { if (!dedos.size) movio = 0; dedos.set(e.pointerId, [e.clientX, e.clientY]); });
window.addEventListener("pointermove", (e) => {
  const a = dedos.get(e.pointerId); if (!a || !base) return;
  const b = [e.clientX, e.clientY], k = ver.w / tam()[0], caja = $("#lienzo").getBoundingClientRect();
  movio += Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (dedos.size === 2) {
    const o = [...dedos].find(([id]) => id !== e.pointerId)[1];
    const f = Math.hypot(b[0] - o[0], b[1] - o[1]) / (Math.hypot(a[0] - o[0], a[1] - o[1]) || 1);
    ver.x -= (b[0] - a[0]) * k / 2; ver.y -= (b[1] - a[1]) * k / 2;
    dedos.set(e.pointerId, b);
    zoom(f, (b[0] + o[0]) / 2 - caja.left, (b[1] + o[1]) / 2 - caja.top);
  } else if (movio > 6) {
    ver.x -= (b[0] - a[0]) * k; ver.y -= (b[1] - a[1]) * k;
    dedos.set(e.pointerId, b); aplicarVista();
  } else dedos.set(e.pointerId, b);
});
["pointerup", "pointercancel"].forEach((t) => window.addEventListener(t, (e) => dedos.delete(e.pointerId)));
svg.addEventListener("click", (e) => { const c = e.target.dataset?.c; if (c && movio <= 6) elegir(c === st.com ? "" : c); });
svg.addEventListener("wheel", (e) => {
  if (!base) return;
  e.preventDefault(); const r = $("#lienzo").getBoundingClientRect();
  zoom(Math.exp(-e.deltaY * .002), e.clientX - r.left, e.clientY - r.top);
}, { passive: false });
$("#mas").onclick = () => (st.com && calles ? calles.zoomIn() : base && zoom(1.6));
$("#menos").onclick = () => (st.com && calles ? calles.zoomOut() : base && zoom(1 / 1.6));
let anchoPrevio = 0;
new ResizeObserver(() => { const w = tam()[0]; if (base && w !== anchoPrevio) encuadrar(base); else if (base) aplicarVista(); anchoPrevio = w; }).observe($("#lienzo"));

// ---------- Mapa de calles con pines ----------
let calles = null, cargando = null, marcas = [], puntos = [], abierto = null, yo = null, marcaYo = null, comDibujada = "";
const cajaCom = (n) => {
  let c = [1 / 0, 1 / 0, -1 / 0, -1 / 0]; const f = formas.find((o) => o.n === n);
  if (!f) return null;
  c = f.caja; return [[c[0] / kx / 1e4, -c[3] / 1e4], [c[2] / kx / 1e4, -c[1] / 1e4]];
};
const bordeCom = (n) => ({ type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: (formas.find((o) => o.n === n)?.anillos || []).map((a) => [...a, a[0]].map(([x, y]) => [x / kx / 1e4, -y / 1e4])) } });
function cargarCalles() {
  return cargando ||= (async () => {
    await Promise.all([
      new Promise((ok) => { const l = Object.assign(document.createElement("link"), { rel: "stylesheet", href: "vendor/maplibre-gl.css", onload: ok, onerror: ok }); document.head.prepend(l); }),
      new Promise((ok, mal) => document.head.append(Object.assign(document.createElement("script"), { src: "vendor/maplibre-gl.js", onload: ok, onerror: () => mal(new Error("no cargó el mapa")) }))),
    ]);
    const oscuro = matchMedia("(prefers-color-scheme:dark)").matches;
    // Sin el fondo de calles (sin conexión o bloqueado) los pines se ven igual sobre el borde de la comuna
    let estilo = { version: 8, sources: {}, layers: [{ id: "fondo", type: "background", paint: { "background-color": oscuro ? "#18201d" : "#eef1f0" } }] };
    try {
      const r = await fetch(`https://tiles.openfreemap.org/styles/${oscuro ? "dark" : "positron"}`, { signal: AbortSignal.timeout(8000) });
      if (r.ok) estilo = await r.json();
    } catch (e) { /* queda el fondo liso */ }
    const m = new maplibregl.Map({ container: "calles", style: estilo, bounds: cajaCom(st.com) || undefined, maxZoom: 18.5, attributionControl: { compact: true }, dragRotate: false, pitchWithRotate: false,
      locale: { "AttributionControl.ToggleAttribution": "Ver créditos del mapa" } });
    m.touchZoomRotate.disableRotation();
    m.on("load", () => {
      m.addSource("comuna", { type: "geojson", data: bordeCom(st.com || comDibujada) });
      m.addLayer({ id: "comuna", type: "line", source: "comuna", paint: { "line-color": getComputedStyle(document.documentElement).getPropertyValue("--accent").trim(), "line-width": 2.5, "line-opacity": .75 } });
    });
    m.on("move", agendar);
    m.on("click", (e) => { if (!e.originalEvent.target.closest?.(".pin,.racimo")) cerrarFicha(); });
    return calles = m;
  })();
}
let cuadro = 0;
const agendar = () => { cuadro ||= requestAnimationFrame(() => { cuadro = 0; ponerMarcas(); }); };
// Un punto por lugar, con todos sus descuentos
function armarPuntos(lista) {
  const m = new Map();
  for (const d of lista) for (const [lat, lng, tipo, com, dir] of PINES[d.id] || []) {
    if (com !== st.com) continue;
    const k = lat + "," + lng;
    if (!m.has(k)) m.set(k, { k, lat, lng, tipo, dir, ds: [] });
    const p = m.get(k); p.ds.push(d);
    if (tipo === "e" && p.tipo !== "e") { p.tipo = tipo; p.dir = dir; }
  }
  puntos = [...m.values()];
  puntos.forEach((p) => { p.ds.sort(porPct); p.pct = p.ds[0].pct; });
  puntos.sort((a, b) => (b.pct ?? 0) - (a.pct ?? 0));
}
async function abrirCalles() {
  const c = st.com;
  $("#calles").hidden = false; $("#volver").hidden = false; $("#lienzo").classList.add("calles");
  let m;
  try { m = await cargarCalles(); } catch (e) { cargando = null; mensaje("No se pudo abrir el mapa de calles. La lista de abajo sigue disponible."); cerrarCalles(); return; }
  if (st.com !== c || comDibujada === c) return ponerMarcas();
  comDibujada = c; m.resize();
  m.getSource("comuna")?.setData(bordeCom(c));
  encuadrarPines(false);
}
// Encuadra los pines; las comunas grandes (Las Condes llega a la cordillera) quedarían lejísimos si se usara su borde
function encuadrarPines(animar) {
  if (!calles || !st.com) return;
  let b = cajaCom(st.com);
  if (puntos.length) {
    const la = puntos.map((p) => p.lat).sort((x, y) => x - y), lo = puntos.map((p) => p.lng).sort((x, y) => x - y);
    b = [[lo[0], la[0]], [lo.at(-1), la.at(-1)]];
  }
  if (b) calles.fitBounds(b, { padding: { top: 76, bottom: 40, left: 40, right: 66 }, maxZoom: 15.5, animate: animar });
  ponerMarcas();
}
function cerrarCalles() {
  $("#calles").hidden = true; $("#volver").hidden = true; $("#lienzo").classList.remove("calles");
  cerrarFicha(); comDibujada = ""; if (base) encuadrar(base);
}
const PIN = (t) => `<svg viewBox="0 0 46 54" aria-hidden="true"><path d="M23 52C17 43 3 36 3 21a20 19 0 0 1 40 0C43 36 29 43 23 52Z"/><text x="23" y="26">${t}</text></svg>`;
// Los pines que se tapan se juntan en un círculo con la cantidad; al tocarlo, el mapa se acerca
function ponerMarcas() {
  marcas.forEach((m) => m.remove()); marcas = [];
  if (!calles || !st.com) return;
  const grupos = [];
  const fin = calles.getZoom() >= 18;
  for (const p of puntos) {
    const q = calles.project([p.lng, p.lat]);
    const g = !fin && grupos.find((o) => Math.hypot(o.q.x - q.x, o.q.y - q.y) < 30);
    if (g) { g.ps.push(p); } else grupos.push({ q, ps: [p] });
  }
  for (const { ps } of grupos) {
    const b = document.createElement("button"), p = ps[0]; b.type = "button";
    let en = [p.lng, p.lat];
    if (ps.length === 1) {
      const n = p.ds.length;
      b.className = `pin${p.tipo === "e" ? "" : " aprox"}${p.k === abierto ? " sel" : ""}`;
      b.innerHTML = PIN(p.pct != null ? +p.pct + "%" : "★");
      b.setAttribute("aria-label", `${p.ds[0].comercio}, ${p.pct != null ? p.pct + "%" : "beneficio"}${n > 1 ? ` y ${n - 1} más` : ""}`);
      if (n > 1) b.insertAdjacentHTML("beforeend", `<span class="cuantos">${n}</span>`);
      b.onclick = (e) => { e.stopPropagation(); abrirFicha(p); };
    } else {
      const n = new Set(ps.flatMap((x) => x.ds.map((d) => d.id))).size, t = n > 30 ? 52 : n > 9 ? 46 : 40;
      en = [ps.reduce((a, x) => a + x.lng, 0) / ps.length, ps.reduce((a, x) => a + x.lat, 0) / ps.length];
      b.className = "racimo"; b.style.width = b.style.height = t + "px"; b.textContent = n;
      b.setAttribute("aria-label", `${plural(n)} juntos: acercar`);
      b.onclick = (e) => {
        e.stopPropagation(); cerrarFicha();
        const z = calles.getZoom(), cam = calles.cameraForBounds([[Math.min(...ps.map((x) => x.lng)), Math.min(...ps.map((x) => x.lat))], [Math.max(...ps.map((x) => x.lng)), Math.max(...ps.map((x) => x.lat))]], { padding: 70 });
        calles.easeTo({ center: cam?.center || en, zoom: Math.min(18.5, Math.max(z + 1.2, cam?.zoom || 0)) });
      };
    }
    marcas.push(new maplibregl.Marker({ element: b, anchor: ps.length === 1 ? "bottom" : "center" }).setLngLat(en).addTo(calles));
  }
  marcaYo?.remove();
  if (yo) marcaYo = new maplibregl.Marker({ element: Object.assign(document.createElement("div"), { className: "yo" }) }).setLngLat(yo).addTo(calles);
}
const TIPO = { e: "", a: "Ubicación aproximada según la numeración de la calle.", n: "Ubicado por el nombre del local: confirma la dirección." };
function abrirFicha(p) {
  abierto = p.k; ponerMarcas();
  const uno = p.ds.length === 1 || p.ds.every((d) => norm(d.comercio) === norm(p.ds[0].comercio)), dir = p.dir ? `${p.dir}${norm(p.dir).includes(norm(st.com)) ? "" : ", " + st.com}` : st.com;
  const q = p.tipo === "e" ? `${p.lat},${p.lng}` : `${uno ? p.ds[0].comercio + ", " : ""}${dir}, Chile`;
  $("#ficha").innerHTML = `<div class="fcab"><p><b>${uno ? esc(p.ds[0].comercio) : plural(p.ds.length) + " en este lugar"}</b>${uno || p.tipo === "e" ? esc(dir) : ""}${TIPO[p.tipo] ? `<br>${TIPO[p.tipo]}` : ""}<br>
    <a href="https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(q)}" target="_blank" rel="noopener">Cómo llegar</a></p><button id="cerrarFicha" aria-label="Cerrar">✕</button></div><ul class="filas">${p.ds.map(fila).join("")}</ul>`;
  $("#ficha").hidden = false; $("#ficha").scrollTop = 0;
}
function cerrarFicha() { if ($("#ficha").hidden) return; $("#ficha").hidden = true; abierto = null; ponerMarcas(); }
function verEnMapa(id) {
  const p = puntos.find((x) => x.ds.some((d) => d.id === id)); if (!p || !calles) return;
  cerrar(); $("#lienzo").scrollIntoView({ block: "center" });
  calles.jumpTo({ center: [p.lng, p.lat], zoom: Math.max(16, calles.getZoom()) }); abrirFicha(p);
}
const norm = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

// ---------- Lista ----------
const fmtDias = (ds) => {
  if (!ds.length) return "día: ver condiciones";
  if (ds.length === 7) return "todos los días";
  const o = [...ds].sort((a, b) => a - b);
  return o.length > 2 && o.every((x, i) => !i || x === o[i - 1] + 1) ? `${DIAS[o[0]]} a ${DIAS[o.at(-1)]}` : o.map((x) => DIAS[x]).join(", ");
};
const porPct = (a, b) => (b.pct ?? -1) - (a.pct ?? -1) || a.comercio.localeCompare(b.comercio, "es");
const fila = (d) => `<li><button class="fila" data-id="${esc(d.id)}">${d.pct != null ? `<span class="p">${+d.pct}%</span>` : `<span class="p sin">Beneficio</span>`}
  <span><b>${esc(d.comercio)}</b><small>${esc(banco(d.banco)[0])} · ${fmtDias(d.dias)}${d.tope ? " · con tope" : ""}</small></span>${logo(d.banco)}</button></li>`;
const cuando = () => st.dia === null ? "cualquier día" : st.dia === HOY ? "hoy" : DIAS_L[st.dia];

function render() {
  cuenta = new Map();
  const enCom = [], enReg = [], enChile = []; let sinDia = 0;
  for (const d of DATOS) {
    const a = alcance(d); if (!a) continue;
    if (st.dia !== null && !d.dias.length && Array.isArray(a) && (!st.com || a.includes(st.com)) && pasa(d, null)) sinDia++;
    if (!pasa(d)) continue;
    if (a === "chile") enChile.push(d);
    else if (a === "region") enReg.push(d);
    else { a.forEach((c) => cuenta.set(c, (cuenta.get(c) || 0) + 1)); if (a.includes(st.com)) enCom.push(d); }
  }
  pintar(); selectores(); chips();
  const nota = sinDia ? `<p class="lnota">${plural(sinDia)} más no ${sinDia === 1 ? "informa" : "informan"} día. Elige “Todos” para ${sinDia === 1 ? "verlo" : "verlos"}.</p>` : "";
  const lista = $("#lista");
  if (!st.com) {
    const top = [...cuenta].sort((a, b) => b[1] - a[1]).slice(0, 10);
    lista.innerHTML = `<div class="lcab"><div><h2>Elige tu comuna</h2><p>${esc(region().nombre)}, ${cuando()}</p></div></div>` +
      (top.length ? `<ul class="filas">${top.map(([c, n]) => `<li><button class="fila" data-ir="${esc(c)}"><span class="p">${n}</span><span><b>${esc(c)}</b><small>${n === 1 ? "descuento" : "descuentos"}</small></span><span aria-hidden="true">›</span></button></li>`).join("")}</ul>`
        : `<div class="empty">No hay descuentos por comuna con estos filtros. Prueba con otro día o rubro.</div>`) + nota;
    return;
  }
  const otros = [["En toda la región", enReg], ["En todo Chile u online", enChile]];
  enCom.sort(porPct);
  const previos = puntos.map((p) => p.k).join();
  armarPuntos(enCom); abierto = null; $("#ficha").hidden = true;
  if (calles && comDibujada === st.com && puntos.map((p) => p.k).join() !== previos) encuadrarPines(true);
  const conPin = enCom.filter((d) => puntos.some((p) => p.ds.includes(d))), sinPin = enCom.filter((d) => !conPin.includes(d));
  $("#leyenda").innerHTML = conPin.length ? `<span class="marca">${conPin.length} de ${plural(enCom.length)} con ubicación.</span>${puntos.some((p) => p.tipo !== "e") ? " Borde punteado: ubicación aproximada." : ""}` : enCom.length ? "Los bancos no informan la dirección de estos locales." : "";
  lista.innerHTML = `<div class="lcab"><div><h2>${esc(st.com)}</h2><p>${plural(enCom.length)} ${cuando()}${st.rubro ? " en " + RUBROS[st.rubro].toLowerCase() : ""}</p></div></div>` +
    (enCom.length ? (conPin.length ? `<ul class="filas">${conPin.slice(0, st.n).map(fila).join("")}</ul>` : "") : `<div class="empty">No hay descuentos propios de ${esc(st.com)} con estos filtros. Mira más abajo los que valen en todo Chile.</div>`) +
    (conPin.length > st.n ? `<button class="vermas" id="vermas">Ver ${Math.min(POR_PAGINA, conPin.length - st.n)} más</button>` : "") +
    (sinPin.length ? `<details${conPin.length ? "" : " open"}><summary class="grupo">Sin ubicación exacta (${sinPin.length})</summary><p class="lnota" style="margin:0 0 8px">Valen en ${esc(st.com)}, pero no encontramos la dirección del local.</p><ul class="filas">${sinPin.map(fila).join("")}</ul></details>` : "") + nota +
    otros.map(([t, l]) => l.length ? `<details><summary class="grupo">${t} (${l.length})</summary><ul class="filas">${l.sort(porPct).slice(0, 60).map(fila).join("")}</ul>${l.length > 60 ? `<p class="lnota">Se muestran los 60 mayores. Filtra por rubro para ver el resto.</p>` : ""}</details>` : "").join("");
}
function selectores() {
  $("#comuna").innerHTML = `<option value="">Todas</option>` + region().comunas.map((c) => `<option value="${esc(c)}"${c === st.com ? " selected" : ""}>${esc(c)}${cuenta.get(c) ? ` (${cuenta.get(c)})` : ""}</option>`).join("");
}
function chips() {
  $("#dias").innerHTML = [["", "Todos", st.dia === null], [HOY, "Hoy", st.dia === HOY], ...DIAS.map((d, i) => [i, d, st.dia === i]).filter((x) => x[0] !== HOY)]
    .map(([v, t, on]) => `<button class="chip" data-dia="${v}" aria-pressed="${on}">${t}</button>`).join("");
  const box = $("#bancos"), x = box.scrollLeft, usados = new Set(DATOS.map((d) => d.banco));
  box.innerHTML = [...new Set([...Object.keys(BANCOS), ...usados])].filter((b) => usados.has(b))
    .map((b) => `<button class="chip bankchip" data-banco="${esc(b)}" aria-pressed="${st.bancos.has(b)}">${logo(b)}${esc(banco(b)[0])}</button>`).join("");
  box.scrollLeft = x;
}
function elegir(c, mover = true) {
  const otra = c !== st.com;
  st.com = c; st.n = POR_PAGINA; mensaje("");
  if (otra) { puntos = []; comDibujada = ""; }
  render();
  if (c) abrirCalles(); else cerrarCalles();
  if (c && mover && matchMedia("(max-width:899px)").matches) {
    const r = $("#lienzo").getBoundingClientRect();
    if (r.bottom > innerHeight - 60 || r.top < 0) scrollBy({ top: r.top - 12, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
  }
}
function cambiarRegion(r) { st.reg = r; st.com = ""; ls.set("mapaReg", r); $("#region").value = r; dibujar(); render(); cerrarCalles(); }

// ---------- Detalle ----------
const fecha = (s) => { if (!s) return "…"; const [y, m, d] = s.split("-"); return `${+d} de ${MESES[+m - 1]} ${y}`; };
let volver = null;
function detalle(id) {
  const d = DATOS.find((x) => x.id === id); if (!d) return;
  const nom = banco(d.banco)[0], dr = $("#drawer"), local = (d.comunas || []).includes(st.com) && !/^online$/i.test(d.modalidad || "");
  const f = [["Días", fmtDias(d.dias)], ["Rubro", RUBROS[d.rubro] || "Otros"], ["Tarjetas", d.tarjetas.join(", ") || "Ver condiciones"], ["Tipo", d.tipos.map((t) => TIPOS[t]).join(", ")],
    ["Tope", d.tope || "Ver condiciones"], ["Ubicación", (d.comunas || []).join(", ") || (d.regiones || []).map((r) => REGIONES.find((x) => x.id === r)?.nombre || r).join(", ") || "Todo Chile u online"],
    ["Vigencia", d.vigencia_desde || d.vigencia_hasta ? `${fecha(d.vigencia_desde)} al ${fecha(d.vigencia_hasta)}` : "Ver condiciones"]];
  dr.innerHTML = `<button class="close" id="cerrar">Cerrar</button><div style="display:flex;gap:10px;align-items:center">${logo(d.banco)}<strong>${esc(nom)}</strong></div>
  <div class="big">${d.pct != null ? +d.pct + "%" : "Beneficio"}</div><h2>${esc(d.comercio)}</h2>${d.titulo && d.titulo !== d.comercio ? `<strong>${esc(d.titulo)}</strong>` : ""}
  ${d.descripcion ? `<p class="desc">${esc(d.descripcion)}</p>` : ""}<dl>${f.map(([a, b]) => `<dt>${a}</dt><dd>${esc(b)}</dd>`).join("")}</dl>
  ${puntos.some((p) => p.ds.includes(d)) ? `<button class="vermas" data-vermapa="${esc(d.id)}">Ver en el mapa</button>` : ""}
  ${local ? `<a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${d.comercio}, ${st.com}, Chile`)}" target="_blank" rel="noopener">Buscar el local en Google Maps</a>` : ""}
  ${/^https?:/.test(d.url || "") ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">Ver condiciones en el sitio de ${esc(nom)}</a>` : ""}`;
  dr.style.setProperty("--rc", "var(--accent)");
  volver = document.activeElement; dr.hidden = false; dr.scrollTop = 0; $("#scrim").hidden = false; $("#cerrar").focus();
}
function cerrar() { if ($("#drawer").hidden) return; $("#drawer").hidden = true; $("#scrim").hidden = true; volver?.focus(); }

// ---------- Mi ubicación ----------
function mensaje(t) { $("#ubicMsg").textContent = t; $("#ubicMsg").hidden = !t; }
$("#ubicar").onclick = () => {
  const falla = () => mensaje("No pudimos leer tu ubicación. Elige tu comuna en la lista o tócala en el mapa.");
  if (!base) return;
  if (!navigator.geolocation) return falla();
  mensaje("Buscando tu comuna…");
  navigator.geolocation.getCurrentPosition(({ coords }) => {
    const x = coords.longitude * 1e4, y = coords.latitude * 1e4;
    for (const [rid, comunas] of Object.entries(GEO)) for (const [n, anillos] of Object.entries(comunas)) {
      const abs = anillos.map((a) => { let u = 0, v = 0; const p = []; for (let i = 0; i < a.length; i += 2) p.push([u += a[i], v += a[i + 1]]); return p; });
      if (dentro(abs, x, y)) { yo = [coords.longitude, coords.latitude]; if (rid !== st.reg) cambiarRegion(rid); elegir(n); return; }
    }
    mensaje("Tu ubicación parece estar fuera de Chile. Elige una comuna en la lista.");
  }, falla, { timeout: 10000, maximumAge: 300000 });
};

// ---------- Eventos y carga ----------
document.addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const ds = b.dataset;
  if (ds.id) detalle(ds.id);
  else if (ds.vermapa) verEnMapa(ds.vermapa);
  else if (b.id === "volver") elegir("");
  else if (b.id === "cerrarFicha") cerrarFicha();
  else if (ds.ir !== undefined) elegir(ds.ir);
  else if (ds.dia !== undefined) { st.dia = ds.dia === "" ? null : +ds.dia; st.n = POR_PAGINA; render(); $(`[data-dia="${ds.dia}"]`).focus({ preventScroll: true }); }
  else if (ds.banco) { st.bancos.has(ds.banco) ? st.bancos.delete(ds.banco) : st.bancos.add(ds.banco); st.n = POR_PAGINA; render(); $(`[data-banco="${ds.banco}"]`).focus({ preventScroll: true }); }
  else if (b.id === "vermas") { st.n += POR_PAGINA; render(); }
  else if (b.id === "cerrar") cerrar();
});
$("#scrim").onclick = cerrar;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { $("#drawer").hidden ? cerrarFicha() : cerrar(); } });
$("#region").onchange = (e) => cambiarRegion(e.target.value);
$("#comuna").onchange = (e) => elegir(e.target.value, false);
$("#rubro").onchange = (e) => { st.rubro = e.target.value; st.n = POR_PAGINA; render(); };

(async () => {
  try {
    const pedir = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(`${u}: ${r.status}`); return r.json(); });
    const [d, r, g, l, p] = await Promise.all([pedir("data/descuentos.json"), pedir("data/regiones.json"), pedir("data/comunas.json"), pedir("logos/index.json").catch(() => ({})), pedir("data/locales.json").catch(() => ({}))]);
    REGIONES = r.regiones; GEO = g; LOGOS = l; PINES = p; BINFO = d.bancos || {};
    DATOS = d.descuentos.filter((x) => !x.vigencia_hasta || x.vigencia_hasta >= FECHA);
    if (!region()) st.reg = "RM";
    const gen = new Date(d.generado);
    $("#mes").textContent = `${MESES[gen.getMonth()]} ${gen.getFullYear()}`.replace(/^./, (c) => c.toUpperCase());
    const malos = Object.values(BINFO).filter((b) => b.estado === "error").map((b) => b.nombre);
    if (malos.length) { $("#avisoTexto").textContent = `No se pudo actualizar: ${malos.join(", ")}. Se muestran sus datos anteriores.`; $("#aviso").hidden = false; }
    $("#region").innerHTML = REGIONES.map((x) => `<option value="${x.id}"${x.id === st.reg ? " selected" : ""}>${esc(x.nombre)}</option>`).join("");
    const usados = new Set(DATOS.map((x) => x.rubro));
    $("#rubro").innerHTML = `<option value="">Todos</option>` + Object.entries(RUBROS).filter(([k]) => usados.has(k)).map(([k, n]) => `<option value="${k}"${k === st.rubro ? " selected" : ""}>${n}</option>`).join("");
    if (!usados.has(st.rubro)) st.rubro = "";
    $("#pie").innerHTML = `<p class="descargo"><b>Importante:</b> en el mapa solo se muestran con un pin los descuentos publicados con una dirección exacta, con comuna y región, o cuyo local pudimos identificar (borde punteado: ubicación aproximada). Los demás aparecen en la lista de cada comuna, como “Sin ubicación exacta”, “En toda la región” o “En todo Chile u online”.</p><span>Actualizado el ${esc(gen.toLocaleDateString("es-CL", { dateStyle: "long" }))}, con datos de los sitios públicos de cada institución. No estamos afiliados a ningún banco: revisa siempre las condiciones oficiales.</span><span>Límites comunales: BCN y OCHA vía geoBoundaries (CC BY 3.0 IGO), simplificados. Direcciones de los locales: © colaboradores de OpenStreetMap (ODbL).</span>`;
    dibujar(); render();
  } catch (e) {
    $("#lista").innerHTML = `<div class="empty">No se pudieron cargar los descuentos (${esc(e.message)}). Recarga la página en unos minutos.</div>`;
  }
})();
