"use strict";
// =====================================================================
// Clips 2D: convierte tus mejores momentos en vídeo (MP4 si el navegador puede, si no WebM).
// Dibuja con el mismo motor que la Replay (Replay.engine) en un lienzo de vídeo con killfeed,
// marcador, contador de bajas, cámara lenta en cada baja y tarjetas de título. Todo en tu PC.
// =====================================================================
const CLIP_KEY = "cs2fp.clipOpts";
const clipOpts = Object.assign({ fmt: "16:9", q: "2160", cam: "follow", slow: true, title: true, names: true, zones: false, marks: true, n: 5,
  enc: "auto", rc: "qp", qp: 16, mbps: 0, gop: "1", chroma: "444", order: "best" },
  (() => { try { return JSON.parse(localStorage.getItem(CLIP_KEY) || "{}"); } catch { return {}; } })());
const saveClipOpts = () => { try { localStorage.setItem(CLIP_KEY, JSON.stringify(clipOpts)); } catch { } };
let clipData = null, clipSel = new Set(), clipJob = null, clipLastUrl = null;

// ---------------------------------------------------------------- utilidades de vídeo
function clipMime() {
  const c = ["video/mp4;codecs=avc1.640028", "video/mp4;codecs=avc1.4D401F", "video/mp4;codecs=avc1.42E01F", "video/mp4",
    "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
  return c.find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
}
// Reloj en un Worker: sigue marcando el ritmo aunque la pestaña quede en segundo plano
function clipTimer(fps, fn) {
  const w = new Worker(URL.createObjectURL(new Blob([`let t=null;onmessage=e=>{clearInterval(t);if(e.data>0)t=setInterval(()=>postMessage(0),e.data)}`], { type: "text/javascript" })));
  w.onmessage = fn; w.postMessage(1000 / fps);
  return () => { w.postMessage(0); w.terminate(); };
}
const loadImg = src => new Promise(res => { const i = new Image(); i.onload = () => res(i); i.onerror = () => res(null); i.src = src; });
const iconCache = new Map();
function weaponImg(w) {   // icono del arma ya teñido de blanco (los SVG son máscaras)
  w = String(w || "").replace(/^weapon_/, "");
  if (!iconCache.has(w)) iconCache.set(w, loadImg(`/api/weapon-icon/${encodeURIComponent(w)}`).then(img => {
    if (!img) return null;
    const h = 64, ar = (img.naturalWidth || 300) / (img.naturalHeight || 100), c = document.createElement("canvas");
    c.width = Math.round(h * ar); c.height = h;
    const g = c.getContext("2d"); g.drawImage(img, 0, 0, c.width, c.height);
    g.globalCompositeOperation = "source-in"; g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    return c;
  }));
  return iconCache.get(w);
}
function rrect(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
const easeOut = t => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);
const fmtClock = s => { s = Math.max(0, Math.ceil(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

// ---------------------------------------------------------------- datos de la repetición
const clipSources = new Map();
async function clipSource(mid, onWait) {
  if (clipSources.has(mid)) return clipSources.get(mid);
  let m;
  for (let i = 0; i < 60; i++) {
    m = await api(`/api/replay/${mid}`);
    if (m.ready || m.error) break;
    onWait && onWait();
    await new Promise(r => setTimeout(r, 1500));
  }
  if (!m.ready) throw new Error(m.error || "La repetición de esta partida no está lista");
  const imgs = {};
  await Promise.all(m.layers.map(async l => { imgs[l] = await loadImg(`/api/radar/${m.map}${l ? "?layer=" + l : ""}`); }));
  const src = { meta: m, imgs, rounds: new Map(), notes: api(`/api/replay/${mid}/notes`).catch(() => []) };   // dibujos y notas de la Replay
  src.round = n => {
    if (!src.rounds.has(n)) src.rounds.set(n, api(`/api/replay/${mid}/round/${n}`).then(rd => Replay.engine.prep(rd, m)));
    return src.rounds.get(n);
  };
  clipSources.set(mid, src);
  return src;
}

// Un tramo de vídeo por momento: desde unos segundos antes de tu primera baja hasta poco después de la última
async function clipSegment(h, onWait) {
  const E = Replay.engine, TR = E.TR, src = await clipSource(h.match_id, onWait);
  const hit = src.meta.rounds.find(r => r.start != null && r.start <= h.tick && h.tick <= r.end);
  const rn = hit ? hit.n : h.round, rd = await src.round(rn);
  const marks = (await src.notes).filter(x => x.round === rn);
  // el jugador de la jugada: tú, o el que se eligió en el Buscador de jugadas (compañero o rival)
  const me = (h.sid && rd.players.find(p => p.id === h.sid)) || rd.players.find(p => p.me);
  const mine = rd.kills.filter(k => me && k.a === me.id && !k.tk);
  let t0 = Math.max(rd.freeze_end - TR, h.tick), t1;
  if (mine.length) t0 = Math.min(t0, mine[0].t - 3 * TR);
  t0 = Math.max(rd.start, t0);
  t1 = mine.length ? mine[mine.length - 1].t + 2.5 * TR : t0 + 12 * TR;
  // Clutch o ACE: se ve el cartel de ronda ganada si llega poco después de tu última baja
  if ((h.kinds.includes("clutch") || h.kinds.includes("ace")) && rd.end_tick - t1 < 6 * TR) t1 = Math.max(t1, rd.end_tick + 1.2 * TR);
  if (h.death_tick) t1 = Math.max(t1, h.death_tick + 3 * TR);   // errores: hasta poco después de tu muerte
  const t1full = Math.min(rd.end, t1);   // sin el tope de 60 s (los clips 3D con cortes llegan hasta el final)
  t1 = Math.min(rd.end, t1, t0 + 60 * TR);
  const W = await Promise.all([...new Set(rd.kills.map(k => k.w))].map(async w => [w, await weaponImg(w)]));
  return { h, src, rd, me, mine, t0, t1, t1full, marks, icons: Object.fromEntries(W) };
}

// Clips 3D «con cortes»: solo lo importante de la jugada. Cada baja tuya, con 3 s antes y 2 s después (tu muerte
// y el final de un clutch o ACE, igual); si entre dos tramos hay menos de CUT_GAP s, se quedan juntos para no
// meter cortes de un instante. Si cortar ahorra poco (menos de CUT_MIN s), la jugada va entera.
const CUT_GAP = 4, CUT_MIN = 5;
function clipCuts(s) {
  const TR = Replay.engine.TR, h = s.h, lo = s.t0, hi = s.t1full;
  const w = s.mine.map(k => [k.t - 3 * TR, k.t + 2 * TR]);
  if (h.death_tick) w.push([h.death_tick - 2 * TR, h.death_tick + 3 * TR]);
  if ((h.kinds.includes("clutch") || h.kinds.includes("ace")) && s.rd.end_tick && s.rd.end_tick <= hi) w.push([s.rd.end_tick - TR, s.rd.end_tick + 1.2 * TR]);
  const cuts = [];
  for (const [a, b] of w.map(([a, b]) => [Math.max(lo, a), Math.min(hi, b)]).filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0])) {
    const last = cuts[cuts.length - 1];
    if (last && a - last[1] < CUT_GAP * TR) last[1] = Math.max(last[1], b); else cuts.push([a, b]);
  }
  const keep = cuts.reduce((n, [a, b]) => n + b - a, 0);
  if (!cuts.length || (s.t1full - s.t0) - keep < CUT_MIN * TR) return null;   // poco que cortar: entera
  return cuts.map(([a, b]) => [Math.round(a), Math.round(b)]);
}

// ---------------------------------------------------------------- composición de cada fotograma
const LAYOUTS = {
  "16:9": { W: 1920, H: 1080, map: { x: 56, y: 40, s: 1000 }, side: { x: 1110, y: 40, w: 754 }, feed: { x: 1110, y: 470, w: 754 } },
  "9:16": { W: 1080, H: 1920, map: { x: 40, y: 360, s: 1000 }, side: { x: 40, y: 60, w: 1000 }, feed: { x: 40, y: 1450, w: 1000 } },
};
function clipTheme() {
  const a = themeRGB("--acc-rgb"), a2 = themeRGB("--acc2-rgb"), n = themeRGB("--neon-rgb");
  const rgb = (v, al = 1) => `rgba(${v[0]},${v[1]},${v[2]},${al})`;
  return { acc: a, a2, neon: n, rgb };
}
// Fondo: se pinta una vez (por formato y color) con «dither» de ±1 tono. Sin él, el degradado oscuro de 8 bits
// forma franjas y el codificador lo rompe en cuadritos; con un ruido fijo (igual en todos los fotogramas) desaparecen
// y apenas pesa, porque no cambia entre fotogramas.
const backdropCache = new Map();
// Intensidad del ruido antibandas (tonos arriba/abajo). Medido: con ±1 el codificador lo alisa y vuelven los bloques;
// con ±2 a QP 16 no queda cuadrícula (salto en bordes de bloque ≈ interior) y es invisible a simple vista.
let CLIP_DITHER = 2;
function drawBackdrop(g, L, T) {
  const key = `${L.W}x${L.H}|${T.a2.join(",")}`;
  let c = backdropCache.get(key);
  if (!c) {
    c = document.createElement("canvas"); c.width = L.W; c.height = L.H;
    const b = c.getContext("2d", { willReadFrequently: true });
    const bg = b.createLinearGradient(0, 0, L.W, L.H); bg.addColorStop(0, "#0c0716"); bg.addColorStop(1, "#150c24");
    b.fillStyle = bg; b.fillRect(0, 0, L.W, L.H);
    const gl = b.createRadialGradient(L.W * 0.1, -60, 10, L.W * 0.1, -60, L.W * 0.7); gl.addColorStop(0, T.rgb(T.a2, .38)); gl.addColorStop(1, T.rgb(T.a2, 0));
    b.fillStyle = gl; b.fillRect(0, 0, L.W, L.H);
    const img = b.getImageData(0, 0, L.W, L.H), d = img.data;
    let s = 0x9e3779b9;   // ruido pseudoaleatorio fijo (siempre el mismo patrón)
    for (let i = 0; i < d.length; i += 4) {
      s ^= s << 13; s ^= s >>> 17; s ^= s << 5;
      const n = ((s >>> 0) % (2 * CLIP_DITHER + 1)) - CLIP_DITHER;
      d[i] = Math.max(0, d[i] + n); d[i + 1] = Math.max(0, d[i + 1] + n); d[i + 2] = Math.max(0, d[i + 2] + n);
    }
    b.putImageData(img, 0, 0);
    backdropCache.set(key, c);
  }
  g.drawImage(c, 0, 0, L.W, L.H);
}
function drawBrand(g, x, y, T, size = 34) {
  g.font = `800 ${size}px 'Segoe UI', system-ui, sans-serif`; g.textBaseline = "alphabetic"; g.textAlign = "left";
  g.fillStyle = "#f3eefb"; g.fillText("CS2", x, y);
  g.fillStyle = T.rgb(T.neon); g.shadowColor = T.rgb(T.neon, .9); g.shadowBlur = 16; g.fillText("STATS", x + g.measureText("CS2 ").width, y); g.shadowBlur = 0;
}
const MOM_LABEL = h => h.big ? h.big : h.kinds.includes("ace") ? "ACE" : h.kinds.includes("4k") ? "4K" : h.kinds.includes("clutch") ? (h.tags.find(t => t.startsWith("1v")) || "Clutch").split(" ")[0] : h.kinds.includes("3k") ? "3K" : `${h.damage} DAÑO`;

function drawTitleCard(g, L, T, seg, p) {   // p: 0..1 de la tarjeta
  drawBackdrop(g, L, T);
  const h = seg.h, a = Math.min(1, p * 4, (1 - p) * 4), cx = L.W / 2, cy = L.H / 2 - (L.H > L.W ? 80 : 30);
  g.save(); g.globalAlpha = a; g.textAlign = "center";
  const sc = 0.9 + 0.1 * easeOut(p * 3);
  g.translate(cx, cy); g.scale(sc, sc);
  g.font = `900 ${L.H > L.W ? 230 : 210}px 'Segoe UI', system-ui, sans-serif`;
  { const tw = g.measureText(MOM_LABEL(h)).width, max = L.W * .9;   // textos largos (p. ej. «SIN CAMBIO»): se encogen
    if (tw > max) g.font = `900 ${Math.floor((L.H > L.W ? 230 : 210) * max / tw)}px 'Segoe UI', system-ui, sans-serif`; }
  g.fillStyle = T.rgb(T.neon); g.shadowColor = T.rgb(T.acc, .95); g.shadowBlur = 40;
  g.fillText(MOM_LABEL(h), 0, 0); g.shadowBlur = 0;
  g.restore(); g.save(); g.globalAlpha = a; g.textAlign = "center";
  g.font = "700 48px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#fff";
  g.fillText(`${MAPS(h.map)} · Ronda ${h.round}`, cx, cy + 110);
  g.font = "500 32px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#c9bedb";
  g.fillText(`${h.tags.join(" · ")}`, cx, cy + 165);
  g.fillStyle = "#8d82a0"; g.font = "500 28px 'Segoe UI', system-ui, sans-serif";
  g.fillText(`${new Date(h.played_at).toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" })} · ${h.score_line}`, cx, cy + 212);
  g.restore();
  g.globalAlpha = a; drawBrand(g, L.W > L.H ? 60 : 40, L.H - 50, T, 30); g.globalAlpha = 1;
}
function drawIntro(g, L, T, p, n, who) {
  drawBackdrop(g, L, T);
  const a = Math.min(1, p * 4, (1 - p) * 4), cx = L.W / 2, cy = L.H / 2;
  g.save(); g.globalAlpha = a; g.textAlign = "center";
  g.font = `800 ${L.W > L.H ? 52 : 56}px 'Segoe UI', system-ui, sans-serif`; g.fillStyle = "#c9bedb"; g.fillText("MEJORES MOMENTOS", cx, cy - 70);
  g.translate(cx, cy + 40); const sc = 0.92 + 0.08 * easeOut(p * 2.5); g.scale(sc, sc);
  g.font = `900 ${L.W > L.H ? 150 : 140}px 'Segoe UI', system-ui, sans-serif`;
  g.fillStyle = T.rgb(T.neon); g.shadowColor = T.rgb(T.acc, .95); g.shadowBlur = 40; g.fillText((who || "CS2").slice(0, 16), 0, 0); g.shadowBlur = 0;
  g.restore(); g.save(); g.globalAlpha = a; g.textAlign = "center";
  g.font = "500 30px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#8d82a0"; g.fillText(`${n} jugadas · CS2`, cx, cy + 130);
  g.restore();
}

function drawGameFrame(g, L, T, seg, st, frac) {
  const E = Replay.engine, TR = E.TR, rd = seg.rd, t = st.V.tick;
  drawBackdrop(g, L, T);
  // --- mapa (motor de la Replay) en su recuadro con borde neón
  E.drawScene(st.mg, st.V);
  const M = L.map;
  g.save(); rrect(g, M.x, M.y, M.s, M.s, 22); g.clip(); g.drawImage(st.mc, M.x, M.y, M.s, M.s); g.restore();
  g.save(); rrect(g, M.x, M.y, M.s, M.s, 22); g.strokeStyle = T.rgb(T.acc, .9); g.lineWidth = 3; g.shadowColor = T.rgb(T.acc, .8); g.shadowBlur = 18; g.stroke(); g.restore();
  // barra de progreso del clip bajo el mapa
  g.fillStyle = "rgba(255,255,255,.08)"; rrect(g, M.x, M.y + M.s + 14, M.s, 6, 3); g.fill();
  g.fillStyle = T.rgb(T.neon); rrect(g, M.x, M.y + M.s + 14, Math.max(6, M.s * frac), 6, 3); g.fill();
  if (st.slow || st.ff) {
    g.font = "800 22px 'Segoe UI', system-ui, sans-serif"; g.textAlign = "right"; g.fillStyle = st.slow ? T.rgb(T.neon) : "rgba(255,255,255,.75)";
    g.fillText(st.slow ? "CÁMARA LENTA" : "×3 ▸▸", M.x + M.s - 18, M.y + 40); g.textAlign = "left";
  }

  // --- cabecera: marca, mapa, ronda, marcador y reloj
  const S = L.side, sb = rd.score_before, mySide = seg.me?.side;
  const land = L.W > L.H;
  drawBrand(g, S.x, S.y + 40, T, land ? 34 : 40);
  g.font = `800 ${land ? 54 : 58}px 'Segoe UI', system-ui, sans-serif`; g.fillStyle = "#fff"; g.textAlign = land ? "left" : "right";
  const titleX = land ? S.x : S.x + S.w;
  g.fillText(MAPS(seg.h.map).toUpperCase(), titleX, land ? S.y + 120 : S.y + 48);
  g.font = `600 ${land ? 30 : 32}px 'Segoe UI', system-ui, sans-serif`; g.fillStyle = "#c9bedb";
  const line2 = `Ronda ${rd.n} · `;
  g.fillText(line2 + `CT ${sb.CT} : ${sb.T} T`, titleX, land ? S.y + 168 : S.y + 100);
  g.textAlign = "left";
  // reloj
  let clock; const bomb = E.bombAt(rd, t);
  if (t < rd.freeze_end) clock = "COMPRA " + fmtClock((rd.freeze_end - t) / TR);
  else if (bomb && bomb.k === "planted" && t < (bomb.t2 || Infinity)) clock = "💣 " + Math.max(0, E.BOMB_TIME - (t - bomb.t) / TR).toFixed(1) + " s";
  else clock = fmtClock(E.ROUND_TIME - (Math.min(t, rd.end_tick) - rd.freeze_end) / TR);
  const cy = land ? S.y + 230 : S.y + 150, cx = land ? S.x : S.x;
  g.font = `800 ${land ? 44 : 40}px 'Segoe UI', system-ui, sans-serif`;
  const cw = g.measureText(clock).width + 40;
  g.fillStyle = "rgba(255,255,255,.07)"; rrect(g, cx, cy - 44, cw, 60, 12); g.fill();
  g.fillStyle = bomb && bomb.k === "planted" && t < (bomb.t2 || Infinity) ? "#ff6b6b" : "#fff"; g.fillText(clock, cx + 20, cy);
  if (mySide) {
    g.font = "700 26px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = E.COL[mySide];
    g.fillText(`Tú eres ${mySide}`, cx + cw + 18, cy - 6);
  }

  // --- contador de tus bajas (salta en cada una)
  const mineNow = seg.mine.filter(k => k.t <= t), nk = mineNow.length;
  if (nk) {
    const lastK = mineNow[nk - 1], age = (t - lastK.t) / TR, pop = age < 0.35 ? 1 + 0.35 * (1 - age / 0.35) : 1;
    const bx = land ? S.x + S.w - 150 : S.x + S.w - 160, by = land ? S.y + 175 : S.y + 200;
    g.save(); g.translate(bx, by); g.scale(pop, pop); g.textAlign = "center";
    g.font = "900 120px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = nk >= 5 ? "#fed700" : T.rgb(T.neon);
    g.shadowColor = nk >= 5 ? "rgba(254,215,0,.9)" : T.rgb(T.acc, .95); g.shadowBlur = 30;
    g.fillText(nk >= 5 ? "ACE" : nk + "K", 0, 0); g.shadowBlur = 0;
    g.font = "700 22px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#c9bedb"; g.fillText(nk === 1 ? "1 baja" : `${nk} bajas`, 0, 36);
    g.restore();
  }

  // --- killfeed: las bajas de los últimos 6 s (las tuyas resaltadas)
  const F = L.feed, feed = rd.kills.filter(k => k.t <= t && t - k.t < 6 * TR).slice(-6);
  g.font = "700 22px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#8d82a0"; g.fillText("BAJAS", F.x, F.y - 14);
  feed.forEach((k, i) => {
    const A = rd.byId[k.a], Vv = rd.byId[k.v], pid = seg.me?.id, mineRow = !!pid && (k.a === pid || k.v === pid), y = F.y + i * 64;
    const age = (t - k.t) / TR, a = Math.min(1, age * 6) * (age > 5.4 ? Math.max(0, (6 - age) / 0.6) : 1);
    g.save(); g.globalAlpha = a; g.translate((1 - easeOut(age * 5)) * 40, 0);
    g.fillStyle = mineRow ? T.rgb(T.a2, .35) : "rgba(0,0,0,.42)"; rrect(g, F.x, y, F.w, 54, 10); g.fill();
    if (mineRow) { g.strokeStyle = T.rgb(T.neon, .9); g.lineWidth = 2; g.stroke(); }
    g.font = "700 25px 'Segoe UI', system-ui, sans-serif"; g.textBaseline = "middle";
    let x = F.x + 18;
    const nm = (p, w) => { const s = (p && !p.me && window.Streamer ? Streamer.alias(p.name || "?") : (p?.name || "?")).slice(0, 16); g.fillStyle = E.COL[p?.side] || "#ccc"; g.fillText(s, x, y + 27); x += g.measureText(s).width + 14; };
    if (A && k.a !== k.v) nm(A);
    const ic = seg.icons[k.w];
    if (ic) { const ih = 26, iw = ic.width * ih / ic.height; g.drawImage(ic, x, y + 27 - ih / 2, iw, ih); x += iw + 12; }
    else { g.fillStyle = "#fff"; g.font = "600 20px 'Segoe UI', system-ui, sans-serif"; g.fillText(k.w || "", x, y + 27); x += g.measureText(k.w || "").width + 12; g.font = "700 25px 'Segoe UI', system-ui, sans-serif"; }
    if (k.hs) { g.fillStyle = "#ff5d5d"; g.font = "800 18px 'Segoe UI', system-ui, sans-serif"; g.fillText("HS", x, y + 27); x += 36; g.font = "700 25px 'Segoe UI', system-ui, sans-serif"; }
    nm(Vv);
    g.textBaseline = "alphabetic"; g.restore();
  });

  // --- final de ronda
  if (t >= rd.end_tick) {
    const won = mySide && rd.winner === mySide, age = (t - rd.end_tick) / TR;
    g.save(); g.globalAlpha = Math.min(1, age * 4); g.textAlign = "center";
    const bw = M.s - 160, bx = M.x + 80, by = M.y + M.s / 2 - 50;
    g.fillStyle = won ? "rgba(12,163,12,.82)" : "rgba(224,70,75,.82)"; rrect(g, bx, by, bw, 100, 16); g.fill();
    g.fillStyle = "#fff"; g.font = "800 44px 'Segoe UI', system-ui, sans-serif";
    g.fillText(`${won ? "RONDA GANADA" : "RONDA PERDIDA"} · ${E.REASON[rd.reason] || ""}`.slice(0, 48), M.x + M.s / 2, by + 64);
    g.restore();
  }
}

// ---------------------------------------------------------------- grabación
async function renderClips(moments, { canvas, onProgress, onStatus, isCancelled }) {
  const E = Replay.engine, TR = E.TR, L = LAYOUTS[clipOpts.fmt], T = clipTheme();
  // 4K: el vídeo guarda el color a la mitad de resolución (4:2:0, como todo H.264); a 4K esa mitad es 1920×1080,
  // así que en una pantalla normal los trazos finos de color (disparos, granadas, anillos) se ven completos
  const scale = (+clipOpts.q || 1080) / Math.min(L.W, L.H);
  canvas.width = Math.round(L.W * scale); canvas.height = Math.round(L.H * scale);
  // Lienzo fijo en la CPU (willReadFrequently). Si Chrome lo pasa a la tarjeta gráfica a mitad del vídeo, la conversión
  // de color hacia el codificador cambia (medido: oscuros −9 tonos, claros +12) y realza las motas de compresión.
  const g = canvas.getContext("2d", { willReadFrequently: true, alpha: false });
  onStatus("Preparando las repeticiones…");
  const segs = [];
  for (const h of moments) {
    if (isCancelled()) return null;
    segs.push(await clipSegment(h, () => onStatus(`Preparando la repetición de ${MAPS(h.map)} (la primera vez tarda unos segundos)…`)));
  }
  if (clipOpts.zones && window.Callouts) await Promise.all([...new Set(segs.map(s => s.src.meta.map))].map(m => Callouts.get(m)));
  // Plan de escenas: intro (montaje) + por cada momento: tarjeta + jugada
  const TITLE = 1.9, INTRO = 2.4, OUTRO = 1.6;
  const scenes = [];
  if (segs.length > 1) scenes.push({ k: "intro", dur: INTRO });
  segs.forEach(s => { if (clipOpts.title) scenes.push({ k: "title", seg: s, dur: TITLE }); scenes.push({ k: "game", seg: s }); });
  scenes.push({ k: "outro", dur: OUTRO });
  // Ritmo de cada jugada: cámara lenta en cada baja tuya y avance rápido (×3) en los ratos muertos
  // (más de 3 s lejos de cualquier baja tuya), para que el clip vaya al grano
  const FF = 3;
  const speedAt = (seg, tick) => {
    if (clipOpts.slow && seg.mine.some(k => tick > k.t - 0.45 * TR && tick < k.t + 0.55 * TR)) return 0.35;
    const near = seg.mine.some(k => Math.abs(tick - k.t) < 3 * TR) || tick > seg.rd.end_tick - 1.5 * TR;
    return near || !seg.mine.length || tick < seg.mine[0].t - 3 * TR ? 1 : FF;
  };
  scenes.forEach(sc => {
    if (sc.k !== "game") return;
    let d = 0; for (let tk = sc.seg.t0; tk < sc.seg.t1; tk += TR / 60) d += 1 / 60 / speedAt(sc.seg, tk);
    sc.dur = d;
  });
  const total = scenes.reduce((a, s) => a + s.dur, 0);

  // Solo para el modo de reserva (tasa variable): alta para que los fondos oscuros no se rompan en bloques
  const bps = ({ 720: 8, 1080: 16, 2160: 45 }[clipOpts.q] || 16) * 1e6;

  // Estado del mapa por jugada (cámara y piso propios, para no tocar la Replay abierta)
  const mc = document.createElement("canvas"); mc.width = mc.height = 1024; const mg = mc.getContext("2d");
  const mkState = seg => {
    const meS = seg.me && E.pState(seg.rd, seg.me, seg.t0);
    const follow = clipOpts.cam === "follow" && seg.me ? seg.me.id : null;
    const V = { rd: seg.rd, tick: seg.t0, meta: seg.src.meta, imgs: seg.src.imgs, layer: meS && meS.lower ? "lower" : "", autoLayer: true,
      follow, cam: follow && meS ? { x: meS.x, y: meS.y, z: 2.2 } : { x: 512, y: 512, z: 1 },
      marks: seg.marks, opts: { names: clipOpts.names, cones: true, tracers: true, nades: true, deaths: true, zones: clipOpts.zones, marks: clipOpts.marks } };
    return { V, mc, mg, slow: false };
  };

  // Un fotograma = 1/60 s exacto del vídeo. Antes se avanzaba con el reloj real y se grababa la pantalla:
  // si el navegador se atascaba o la pestaña pasaba a segundo plano, se perdían fotogramas (vídeo congelado y cortado).
  const FPS = 60, DT = 1 / FPS;
  let si = 0, sceneT = 0, st = null, frameNo = 0;
  const drawNext = () => {   // pinta el fotograma siguiente; false cuando ya no quedan
    if (si >= scenes.length) return false;
    const sc = scenes[si];
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.globalAlpha = 1; g.textAlign = "left"; g.textBaseline = "alphabetic"; g.shadowBlur = 0;
    if (sc.k === "intro") drawIntro(g, L, T, sceneT / sc.dur, segs.length, segs.find(x => x.me?.name)?.me.name);
    else if (sc.k === "title") drawTitleCard(g, L, T, sc.seg, sceneT / sc.dur);
    else if (sc.k === "outro") { drawBackdrop(g, L, T); g.globalAlpha = Math.max(0, Math.min(1, sceneT * 3, (sc.dur - sceneT) * 3)); drawBrand(g, L.W / 2 - 170, L.H / 2 + 20, T, 64); g.globalAlpha = 1; }
    else {
      if (!st || st.seg !== sc.seg) { st = mkState(sc.seg); st.seg = sc.seg; }
      const sp = speedAt(sc.seg, st.V.tick); st.slow = sp < 1; st.ff = sp > 1;
      st.V.now = frameNo * 1000 / FPS;           // parpadeos (bomba, fuego) al ritmo del vídeo
      drawGameFrame(g, L, T, sc.seg, st, (st.V.tick - sc.seg.t0) / (sc.seg.t1 - sc.seg.t0));
      st.V.tick += DT * TR * sp;
      if (st.V.tick >= sc.seg.t1) sceneT = sc.dur;  // la jugada acaba al llegar a su último tick
    }
    sceneT += DT; frameNo++;
    if (sceneT >= sc.dur - 1e-9) { si++; sceneT = 0; }
    return true;
  };
  onStatus(`Creando ${segs.length > 1 ? `el montaje de ${segs.length} jugadas` : "el clip"}… (${Math.round(total)} s de vídeo)`);
  const totalFrames = Math.ceil(total * FPS);

  const pick = await pickEncoder(canvas.width, canvas.height, FPS);
  if (pick && pick.native) {
    if (pick.note) toast(pick.note, 7000);
    const chroma = pick.enc.native !== "av1" && clipOpts.chroma === "444" ? "4:4:4" : "4:2:0";
    onStatus(`Creando ${segs.length > 1 ? `el montaje de ${segs.length} jugadas` : "el clip"} con ${pick.enc.label}, color ${chroma}, ${pick.qp != null ? `calidad constante QP ${pick.qp}` : `${pick.mbps} Mbps`}… (${Math.round(total)} s de vídeo)`);
    return nativeEncode({ canvas, g, drawNext, pick, totalFrames, onProgress, onStatus, isCancelled });
  }
  if (typeof VideoEncoder === "function") {
    if (pick) {
      const { cfg, qp, fam } = pick;
      if (pick.note) toast(pick.note, 7000);
      onStatus(`Creando ${segs.length > 1 ? `el montaje de ${segs.length} jugadas` : "el clip"} con ${pick.enc.label}, ${qp != null ? `calidad constante QP ${qp}` : `${pick.mbps} Mbps`}… (${Math.round(total)} s de vídeo)`);
      // Puntos de salto: cada 1 s, 0,5 s o en todos los fotogramas (para editar o retroceder fotograma a fotograma)
      const gopFrames = clipOpts.gop === "0" ? 1 : Math.max(1, Math.round((+clipOpts.gop || 1) * FPS));
      const samples = [];
      let avcC = null, encErr = null;
      const enc = new VideoEncoder({
        output: (chunk, meta) => {
          const d = meta?.decoderConfig?.description;   // configuración del códec (avcC / hvcC): ArrayBuffer o vista
          if (d) avcC = ArrayBuffer.isView(d) ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength).slice() : new Uint8Array(d).slice();
          const data = new Uint8Array(chunk.byteLength); chunk.copyTo(data);
          samples.push({ data, key: chunk.type === "key", ts: chunk.timestamp });
        },
        error: e => { encErr = e; },
      });
      enc.configure(cfg);
      while (drawNext()) {
        if (isCancelled()) { enc.close(); return null; }
        if (encErr) throw encErr;
        const vf = new VideoFrame(canvas, { timestamp: Math.round((frameNo - 1) * 1e6 / FPS), duration: Math.round(1e6 / FPS) });
        const key = (frameNo - 1) % gopFrames === 0;   // punto de salto (fotograma clave)
        // Con calidad constante, los fotogramas clave van algo más finos (de ellos copian los siguientes),
        // salvo si todos son clave
        const q = qp == null ? null : Math.max(0, key && gopFrames > 1 ? qp - 2 : qp);
        enc.encode(vf, q == null ? { keyFrame: key } : { keyFrame: key, [fam === "hevc" ? "hevc" : "avc"]: { quantizer: q } });
        vf.close();
        // No acumular demasiados fotogramas pendientes; y ceder el turno para que la página siga respondiendo
        while (enc.encodeQueueSize > 4) await yieldTask();
        if (frameNo % 3 === 0) { onProgress(Math.min(0.99, frameNo / totalFrames)); await yieldTask(); }
      }
      await enc.flush(); enc.close();
      if (encErr) throw encErr;
      if (!avcC || !samples.length) throw new Error("El codificador de vídeo no devolvió datos");
      // Codificado con la orientación de 30 fps: el nivel H.264 anunciado (p. ej. 5.1 = hasta 4K a 30) se sube a 5.2
      // (4K a 60). Es un byte fijo al principio de la cabecera: no cambia nada más del vídeo.
      if (pick.hinted && fam === "avc") patchAvcLevel(avcC, 52);
      onProgress(1);
      const blob = muxMP4({ width: canvas.width, height: canvas.height, fps: FPS, samples, avcC, fam });
      return { blob, ext: "mp4", seconds: Math.round(frameNo / FPS), frames: frameNo, enc: pick.enc.label, qp, mbps: qp == null ? pick.mbps : null,
        keys: samples.filter(s => s.key).length };
    }
  }
  return recordRealtime(canvas, drawNext, { total, bps, onProgress, isCancelled });
}

// Tarjeta gráfica por ffmpeg (NVENC): cada fotograma (RGBA) va por un WebSocket local (≈ 3 veces más rápido que
// fetch en Chromium) a ffmpeg, que guarda el vídeo directamente en tu carpeta de clips. Dos codificadores:
//  · el de la app de escritorio, en Rust (si está abierta, también desde Chrome): config, fotogramas y «fin» por el WebSocket
//  · el del servidor, en Python (reserva): se pone en marcha y se cierra por HTTP
// Hay unos pocos fotogramas en camino a la vez para que dibujar y codificar se solapen; cada uno se confirma («ok»).
async function nativeEncode({ canvas, g, drawNext, pick, totalFrames, onProgress, onStatus, isCancelled }) {
  const W = canvas.width, H = canvas.height, DEPTH = 4;
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const cfg = { name: window.__clipName, width: W, height: H, codec: pick.enc.native, chroma: clipOpts.chroma,
    rc: pick.qp != null ? "qp" : "bitrate", qp: pick.qp, mbps: pick.mbps, gop: clipOpts.gop === "0" ? 0 : (+clipOpts.gop || 1) };
  const caps = await fetch("/api/clip-enc/caps").then(r => r.json()).catch(() => ({}));
  const rust = !!caps.desktop_ws;
  let job = null;
  if (!rust) {
    const r = await post("/api/clip-enc/start", cfg);
    job = await r.json().catch(() => ({}));
    if (!r.ok || !job.id) throw new Error(job.message || "No se pudo poner en marcha ffmpeg");
  }
  const cancelPy = () => job && post(`/api/clip-enc/${job.id}/cancel`).catch(() => { });
  let n = 0, acked = 0, err = null, waiters = [], info = null, done = null, ending = false;
  const wake = () => { waiters = waiters.filter(w => (w.p() || err) ? (w.r(), false) : true); };
  const until = p => p() || err ? Promise.resolve() : new Promise(r => waiters.push({ p, r }));
  const ws = new WebSocket(rust ? `ws://127.0.0.1:${caps.desktop_ws}/clip` : `ws://127.0.0.1:${job.ws_port}/${job.id}`);
  ws.binaryType = "arraybuffer";
  ws.onmessage = e => {
    const t = String(e.data);
    if (t === "ok") acked++;
    else if (t.startsWith("{")) { const j = JSON.parse(t); if (j.ready) info = j; if (j.done) done = j; }
    else err = err || new Error(t.replace(/^err:/, ""));
    wake();
  };
  ws.onclose = () => { if (!ending && !done) err = err || new Error("Se cortó la conexión con el codificador"); wake(); };
  try {
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error("No se pudo conectar con el codificador")); });
    ws.onerror = null;
    if (rust) { ws.send(JSON.stringify(cfg)); await until(() => info); if (err) throw err; }
    while (drawNext()) {
      if (isCancelled()) { ending = true; ws.close(); await cancelPy(); return null; }   // Rust borra solo el archivo a medias
      if (err) throw err;
      ws.send(g.getImageData(0, 0, W, H).data);
      n++;
      await until(() => acked >= n - DEPTH);
      if (n % 3 === 0) onProgress(Math.min(0.99, n / totalFrames));
    }
    await until(() => acked >= n);
    if (err) throw err;
    onStatus("Cerrando el vídeo…");
    let d;
    if (rust) {
      ws.send("fin");
      await until(() => done);
      if (err) throw err;
      d = done; ending = true; ws.close();
    } else {
      ending = true; ws.close();
      const f = await post(`/api/clip-enc/${job.id}/finish`);
      d = await f.json().catch(() => ({}));
      if (!f.ok) throw new Error(d.message || "ffmpeg no pudo terminar el vídeo");
    }
    onProgress(1);
    const chroma = (rust ? info.chroma : job.chroma) === "444" ? "4:4:4" : "4:2:0";
    return { url: `/api/clips/file?name=${encodeURIComponent(d.name)}`, savedName: d.name, savedPath: d.path, size: d.size, ext: "mp4",
      seconds: Math.round(n / 60), frames: n, encSeconds: d.seconds, encoder: rust ? "rust" : "python",
      enc: `${pick.enc.label} · ${chroma}`, qp: pick.qp, mbps: pick.qp == null ? pick.mbps : null, keys: d.keys, chroma };
  } catch (e) { ending = true; try { ws.close(); } catch { } cancelPy(); throw e; }
}

// avcC: [1, perfil, compat, nivel, …, nº de SPS, (tamaño, SPS)…]; en cada SPS el nivel es el 4.º byte (tras la cabecera NAL)
function patchAvcLevel(avcC, level) {
  if (avcC[3] < level) avcC[3] = level;
  const nSps = avcC[5] & 31; let p = 6;
  for (let i = 0; i < nSps && p + 2 < avcC.length; i++) {
    const len = (avcC[p] << 8) | avcC[p + 1];
    if (avcC[p + 2 + 3] < level) avcC[p + 2 + 3] = level;
    p += 2 + len;
  }
}

// Cede el turno al navegador sin los retrasos de setTimeout en segundo plano
function yieldTask() { return new Promise(r => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0); }); }

// ---------------------------------------------------------------- codificadores que se pueden elegir
// «native»: NVENC por ffmpeg en el servidor (funciona aunque el navegador no deje usar la tarjeta). Los demás: WebCodecs.
const ENCODERS = [
  { id: "nv-h264", fam: "avc", native: "h264", label: "H.264 · NVENC", note: "tarjeta gráfica por ffmpeg: rápido, 4K a 60 fps y color completo; se reproduce en todas partes (en 4:2:0)" },
  { id: "nv-hevc", fam: "hevc", native: "hevc", label: "H.265 · NVENC", note: "menos peso por la misma calidad; VLC sí, algunos PC necesitan la extensión HEVC" },
  { id: "nv-av1", fam: "av1", native: "av1", label: "AV1 · NVENC", note: "el que menos pesa; VLC y Chrome sí, programas antiguos no. Solo color 4:2:0" },
  { id: "h264-hw", fam: "avc", hw: "prefer-hardware", label: "H.264 · tarjeta gráfica", note: "rápido y se reproduce en todas partes" },
  { id: "h264-sw", fam: "avc", hw: "prefer-software", label: "H.264 · procesador", note: "más lento; permite 4K a 60 fps" },
  { id: "hevc-hw", fam: "hevc", hw: "prefer-hardware", label: "H.265 · tarjeta gráfica", note: "con tasa de bits, más nitidez por el mismo peso; VLC y móviles sí, algunos PC necesitan la extensión HEVC" },
];
const AUTO_MBPS = { 720: 8, 1080: 16, 2160: 45 };
const encCodecs = (fam, w, h) => {
  const big = w * h > 2.5e6;   // 4K: nivel 5.2 (H.264) / 5.1 (H.265); 1080p60: 4.2 / 4.1
  return fam === "hevc" ? (big ? ["hvc1.1.6.L153.B0", "hev1.1.6.L153.B0"] : ["hvc1.1.6.L123.B0", "hev1.1.6.L123.B0"])
    : (big ? ["avc1.640034", "avc1.4D0034", "avc1.640033"] : ["avc1.64002A", "avc1.4D002A", "avc1.640033", "avc1.42002A"]);
};
const encCfg = (e, codec, w, h, fps, rc, mbps) => ({
  codec, width: w, height: h, framerate: fps, latencyMode: "quality", hardwareAcceleration: e.hw,
  ...(e.fam === "hevc" ? { hevc: { format: "hevc" } } : { avc: { format: "avc" } }),
  ...(rc === "qp" ? { bitrateMode: "quantizer" } : { bitrateMode: "variable", bitrate: Math.round(mbps * 1e6) }),
});
// Chrome solo anuncia la tarjeta gráfica a 30 fps por encima de 1080p (aunque la tarjeta pueda más). Si a 60 no la acepta,
// se configura con «30» como orientación y se le pasan igualmente los fotogramas con sus tiempos de 60 fps: el vídeo
// sale a 60 fps y luego se corrige el nivel H.264 de la cabecera (hinted) para que los reproductores lo sepan.
let nvCapsP = null;   // qué codificadores NVENC funcionan (lo comprueba el servidor una vez)
const nvCaps = () => nvCapsP || (nvCapsP = fetch("/api/clip-enc/caps").then(r => r.ok ? r.json() : {}).catch(() => ({})));
async function encSupported(e, w, h, fps, rc, mbps = 16) {
  if (e.native) {
    const c = ((await nvCaps()).encoders || {})[e.native];
    return c && c.ok && w <= 4096 && h <= 4096 ? { cfg: null, hinted: false } : null;
  }
  if (typeof VideoEncoder !== "function") return null;
  for (const hint of fps > 30 ? [fps, 30] : [fps]) for (const codec of encCodecs(e.fam, w, h)) {
    const cfg = encCfg(e, codec, w, h, hint, rc, mbps);
    try { if ((await VideoEncoder.isConfigSupported(cfg)).supported) return { cfg, hinted: hint !== fps }; } catch { }
    if (rc === "bitrate") {   // configuración mínima: algunos Chrome rechazan latencyMode/bitrateMode con la tarjeta
      const { latencyMode, bitrateMode, ...min } = cfg;
      try { if ((await VideoEncoder.isConfigSupported(min)).supported) return { cfg: min, hinted: hint !== fps }; } catch { }
    }
  }
  return null;
}
// Qué admite este equipo (para el selector): por codificador, si funciona y si admite calidad constante, a la resolución elegida
async function encoderSupport(w, h, fps = 60) {
  const out = {};
  for (const e of ENCODERS) out[e.id] = { qp: !!(await encSupported(e, w, h, fps, "qp")), br: !!(await encSupported(e, w, h, fps, "bitrate")) };
  return out;
}

// Elige el codificador según tus opciones. Si el elegido no funciona a esa resolución (p. ej. la tarjeta no hace 4K a
// 60 fps), prueba el siguiente y lo avisa. Calidad constante = mismo QP en todo el fotograma (sin bloques en lo oscuro).
async function pickEncoder(w, h, fps) {
  const mbps = +clipOpts.mbps || AUTO_MBPS[clipOpts.q] || 16;
  const auto = clipOpts.enc === "auto" || !ENCODERS.some(e => e.id === clipOpts.enc);
  // Automático: H.264 por NVENC (ffmpeg); si no hay, H.264 por la tarjeta desde el navegador; si no llega (4K a 60 fps),
  // H.264 por el procesador (máxima compatibilidad)
  const byId = id => ENCODERS.find(e => e.id === id);
  const want = auto ? byId("nv-h264") : byId(clipOpts.enc);
  const order = auto ? ["nv-h264", "h264-hw", "h264-sw", "hevc-hw"].map(byId) : [want, ...ENCODERS.filter(e => e !== want)];
  for (const e of order) for (const rc of clipOpts.rc === "qp" ? ["qp", "bitrate"] : ["bitrate"]) {
    const got = await encSupported(e, w, h, fps, rc, mbps);
    if (!got) continue;
    const { cfg, hinted } = got;
    const notes = [];
    if (!auto && e !== want) notes.push(`${want.label} no puede codificar ${Math.min(w, h) >= 2160 ? "4K" : `${Math.min(w, h)}p`} a ${fps} fps en tu equipo: uso ${e.label}`);
    if (!auto && rc !== clipOpts.rc) notes.push(`${e.label} no admite calidad constante: uso ${mbps} Mbps`);
    return { cfg, hinted, fam: e.fam, enc: e, native: !!e.native, qp: rc === "qp" ? Math.max(0, Math.min(51, +clipOpts.qp || 16)) : null, mbps, note: notes.join(" · ") };
  }
  return null;
}

// ---------------------------------------------------------------- MP4 «normal» (no fragmentado)
// ftyp + moov (con duración, índice de fotogramas y puntos de salto) + mdat. El índice va delante del vídeo
// para que se pueda reproducir y saltar al instante en cualquier reproductor y al subirlo a redes.
function muxMP4({ width, height, fps, samples, avcC, fam = "avc" }) {
  const TS = fps * 1000, DUR = 1000, n = samples.length;   // escala de tiempo: 1 fotograma = 1000
  const enc = new TextEncoder();
  const cat = parts => { let len = 0; parts.forEach(p => len += p.length); const o = new Uint8Array(len); let i = 0; parts.forEach(p => { o.set(p, i); i += p.length; }); return o; };
  const u8 = (...a) => new Uint8Array(a);
  const u16 = v => u8(v >> 8 & 255, v & 255);
  const u32 = v => u8(v >>> 24 & 255, v >>> 16 & 255, v >>> 8 & 255, v & 255);
  const i32 = v => u32(v >>> 0);
  const str = s => enc.encode(s);
  const box = (type, ...parts) => { const body = cat(parts); return cat([u32(body.length + 8), str(type), body]); };
  const full = (type, ver, flags, ...parts) => box(type, u8(ver, flags >> 16 & 255, flags >> 8 & 255, flags & 255), ...parts);
  const zeros = k => new Uint8Array(k);
  const matrix = cat([u32(0x00010000), u32(0), u32(0), u32(0), u32(0x00010000), u32(0), u32(0), u32(0), u32(0x40000000)]);

  // Tiempos: orden de decodificación = orden de llegada; si hubiera fotogramas B, se corrigen con ctts + edts
  const dts = samples.map((s, i) => i * DUR);
  const pts = samples.map(s => Math.round(s.ts * TS / 1e6));
  const shift = Math.max(0, ...pts.map((p, i) => dts[i] - p));
  const needCtts = pts.some((p, i) => p + shift !== dts[i]);
  const mediaDur = n * DUR, movieDur = Math.round(n * 1000 / fps);
  const keys = []; samples.forEach((s, i) => s.key && keys.push(i + 1));
  const allKeys = keys.length === n;

  // Bloques («chunks») como los de ffmpeg: uno por punto de salto (o cada ~0,5 s si todos los fotogramas son clave).
  // Con un único bloque gigante el archivo es válido, pero algunos reproductores calculan peor dónde saltar.
  const chunkStarts = [];
  samples.forEach((s, i) => {
    const since = chunkStarts.length ? i - chunkStarts[chunkStarts.length - 1] : Infinity;
    if (!chunkStarts.length || (s.key && (allKeys ? since >= 30 : since >= 1)) || since >= 120) chunkStarts.push(i);
  });
  const chunkLens = chunkStarts.map((st, c) => (chunkStarts[c + 1] ?? n) - st);
  const stscRuns = [];   // [primer bloque (base 1), muestras por bloque]
  chunkLens.forEach((len, c) => { if (!stscRuns.length || stscRuns[stscRuns.length - 1][1] !== len) stscRuns.push([c + 1, len]); });
  const sampleOff = []; { let o = 0; samples.forEach(s => { sampleOff.push(o); o += s.data.length; }); }

  const build = mdatOffset => {
    // H.264 → avc1 + avcC · H.265 → hvc1 + hvcC (los parámetros del códec van en la cabecera, como pide hvc1)
    const entry = box(fam === "hevc" ? "hvc1" : "avc1", zeros(6), u16(1), zeros(16), u16(width), u16(height), u32(0x00480000), u32(0x00480000), u32(0), u16(1),
      zeros(32), u16(0x18), u16(0xffff), box(fam === "hevc" ? "hvcC" : "avcC", avcC));
    const stbl = box("stbl",
      full("stsd", 0, 0, u32(1), entry),
      full("stts", 0, 0, u32(1), u32(n), u32(DUR)),
      ...(needCtts ? [full("ctts", 0, 0, u32(n), cat(samples.flatMap((s, i) => [u32(1), u32(pts[i] + shift - dts[i])])))] : []),
      ...(allKeys ? [] : [full("stss", 0, 0, u32(keys.length), cat(keys.map(u32)))]),   // sin stss = todos son clave
      full("stsc", 0, 0, u32(stscRuns.length), cat(stscRuns.flatMap(([c, k]) => [u32(c), u32(k), u32(1)]))),
      full("stsz", 0, 0, u32(0), u32(n), cat(samples.map(s => u32(s.data.length)))),
      full("stco", 0, 0, u32(chunkStarts.length), cat(chunkStarts.map(i => u32(mdatOffset + sampleOff[i])))));
    const minf = box("minf", full("vmhd", 0, 1, zeros(8)), box("dinf", full("dref", 0, 0, u32(1), full("url ", 0, 1))), stbl);
    const mdia = box("mdia",
      full("mdhd", 0, 0, u32(0), u32(0), u32(TS), u32(mediaDur), u16(0x55c4), u16(0)),
      full("hdlr", 0, 0, u32(0), str("vide"), zeros(12), str("CS2 STATS\0")),
      minf);
    const tkhd = full("tkhd", 0, 3, u32(0), u32(0), u32(1), u32(0), u32(movieDur), zeros(8), u16(0), u16(0), u16(0), u16(0), matrix, u32(width << 16), u32(height << 16));
    // Lista de edición siempre: dice al reproductor que el vídeo empieza en 0 y dura exactamente esto
    const edts = box("edts", full("elst", 0, 0, u32(1), u32(movieDur), i32(shift), u32(0x00010000)));
    const trak = box("trak", tkhd, edts, mdia);
    const mvhd = full("mvhd", 0, 0, u32(0), u32(0), u32(1000), u32(movieDur), u32(0x00010000), u16(0x0100), zeros(10), matrix, zeros(24), u32(2));
    return box("moov", mvhd, trak);
  };
  const ftyp = box("ftyp", str("isom"), u32(0x200), str("isom"), str("iso2"), str(fam === "hevc" ? "hvc1" : "avc1"), str("mp41"));
  let total = 0; samples.forEach(s => total += s.data.length);
  const moov0 = build(0);
  const offset = ftyp.length + moov0.length + 8;
  const moov = build(offset);
  return new Blob([ftyp, moov, u32(total + 8), str("mdat"), ...samples.map(s => s.data)], { type: "video/mp4" });
}

// Reserva para navegadores sin WebCodecs: grabación en tiempo real (puede perder fotogramas si la pestaña se oculta)
async function recordRealtime(canvas, drawNext, { total, bps, onProgress, isCancelled }) {
  const mime = clipMime();
  if (!mime) throw new Error("Este navegador no puede crear vídeo (sin WebCodecs ni MediaRecorder)");
  const stream = canvas.captureStream(0), track = stream.getVideoTracks()[0];
  const rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: bps });
  const chunks = []; rec.ondataavailable = e => e.data.size && chunks.push(e.data);
  const done = new Promise(res => { rec.onstop = res; });
  rec.start(1000);
  let n = 0;
  await new Promise(resolve => {
    const stop = clipTimer(60, () => {
      if (isCancelled() || !drawNext()) { stop(); resolve(); return; }
      track.requestFrame?.(); n++;
      onProgress(Math.min(1, n / 60 / total));
    });
  });
  rec.stop(); await done; stream.getTracks().forEach(t => t.stop());
  if (isCancelled()) return null;
  return { blob: new Blob(chunks, { type: mime.split(";")[0] }), ext: mime.startsWith("video/mp4") ? "mp4" : "webm", seconds: Math.round(n / 60), frames: n };
}

// ---------------------------------------------------------------- interfaz (pestaña Clips → 2D)
async function loadClips() {
  clipsDirty = false;
  const box = $("#clips2d");
  try { clipData = await api("/api/analysis/highlights?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudieron cargar tus momentos.</div>`; return; }
  $("#clipsTag").textContent = `${clipData.items.length} momentos · ${clipMime().startsWith("video/mp4") ? "MP4" : "WebM"}`;
  if (!clipSel.size) clipData.items.slice(0, clipOpts.n).forEach(h => clipSel.add(clipKey(h)));
  renderClipsUI();
  loadClips3D();
}
const clipKey = h => `${h.match_id}:${h.round}`;
// Texto que acompaña al vídeo en Discord
function clipDiscordText(ms) {
  const one = h => `${MOM_LABEL(h).replace(" DAÑO", "")} en ${MAPS(h.map)} (ronda ${h.round})`;
  return ms.length > 1 ? `🎬 Montaje de ${ms.length} jugadas: ${ms.slice(0, 4).map(one).join(", ")}${ms.length > 4 ? "…" : ""}` : `🎬 ${one(ms[0])}`;
}
// Montaje automático: tus mejores jugadas de un periodo (todas, no solo las de la lista), en el orden en que se jugaron
const AUTO_MONT = [["last", "De la última partida"], ["week", "De la semana"], ["month", "Del mes"], ["year", "Del año"]];
async function autoMontage(period, kind = "2d", n = clipOpts.n || 5) {
  const now = new Date(), d0 = new Date(now);
  let q = `who=me&sort=best&limit=${n}`;
  if (period === "week") d0.setDate(now.getDate() - 7);
  else if (period === "month") d0.setMonth(now.getMonth() - 1);
  else if (period === "year") { d0.setMonth(0, 1); d0.setHours(0, 0, 0, 0); }
  if (period === "last") {
    const ms = await api("/api/jugadas?who=me&sort=recent&limit=1");
    if (!ms.items.length) { toast("Aún no hay jugadas con demo"); return; }
    q += `&mid=${ms.items[0].match_id}`;
  } else if (/^\d{4}$/.test(period)) q += `&since=${period}-01-01&until=${+period + 1}-01-01`;
  else q += `&since=${d0.toISOString().slice(0, 10)}`;
  const d = await api("/api/jugadas?" + q);
  const items = d.items.filter(h => h.score >= 2 || h.kills >= 2);
  if (!items.length) { toast("No hay jugadas destacadas en ese periodo"); return; }
  items.sort((a, b) => String(a.played_at).localeCompare(String(b.played_at)) || a.round - b.round);
  goSection(kind === "3d" ? "clips-3d" : "clips-2d");
  setTimeout(() => kind === "3d" ? startClip3D(items) : startClipJob(items), 400);
}
// Orden de la lista: «Mejores» (por puntuación, como llega) o «Por partida» (la más reciente primero y, dentro
// de cada partida, las rondas en orden) para elegir los clips de una partida sin buscarla por la fecha.
function clipGroups(items) {
  if (clipOpts.order !== "recent") return [{ m: null, items }];
  const by = new Map();
  items.forEach(h => { if (!by.has(h.match_id)) by.set(h.match_id, []); by.get(h.match_id).push(h); });
  return [...by.values()].map(a => ({ m: a[0], items: a.sort((x, y) => x.round - y.round) }))
    .sort((a, b) => String(b.m.played_at).localeCompare(String(a.m.played_at)));
}
const clipOrdered = items => clipGroups(items).flatMap(g => g.items);   // el montaje sigue el orden de la lista
function clipMatchHead(g) {
  const m = g.m, all = g.items.every(h => clipSel.has(clipKey(h)));
  return `<div class="clip-match"><b>${new Date(m.played_at).toLocaleString("es-ES", { day: "numeric", month: "short", year: new Date(m.played_at).getFullYear() === new Date().getFullYear() ? undefined : "numeric", hour: "2-digit", minute: "2-digit" })} · ${esc(MAPS(m.map))}</b>
    <span class="res ${m.result}">${resLabel(m.result)}</span> <span class="muted">${esc(m.score_line || "")} · ${g.items.length} ${g.items.length === 1 ? "jugada" : "jugadas"}</span>
    <button type="button" class="linkbtn clip-pickm" data-m="${m.match_id}">${all ? "Quitar la partida" : "Elegir toda la partida"}</button></div>`;
}
// La lista enseña como mucho 3 partidas (en «Mejores», unas 4 filas); el resto, bajando con la barra de la
// derecha. La lista se vuelve a pintar al elegir una jugada: se guarda por dónde ibas para no volver arriba.
const clipScroll = {}, clipRO = {};
function fitClipList(list, key) {
  if (!list) return;
  const fit = () => {
    if (!list.children.length || !list.offsetParent) return;   // pestaña oculta: ya se ajustará al verse
    // Posiciones dentro de la lista entera (no de lo que se ve): sirve aunque esté bajada. Se mide con las
    // jugadas, nunca con las cabeceras, que se quedan pegadas arriba al bajar.
    const lt = list.getBoundingClientRect().top - list.scrollTop;
    const bottom = el => el.getBoundingClientRect().bottom - lt;
    const heads = list.querySelectorAll(".clip-match");
    let end = null;   // la última jugada que se ve sin bajar
    if (heads.length) { if (heads.length > 3) end = heads[3].previousElementSibling; }
    else {
      const its = [...list.querySelectorAll(".clip-it")], t0 = its[0].getBoundingClientRect().top;
      const cols = its.filter(x => Math.abs(x.getBoundingClientRect().top - t0) < 2).length || 1;
      if (its.length > cols * 4) end = its[cols * 4 - 1];
    }
    const want = end ? Math.round(bottom(end) + 4) + "px" : "";
    if (list.style.maxHeight !== want) list.style.maxHeight = want;
    list.classList.toggle("scroll", !!want);
    // Volver a donde ibas en cuanto la lista ya se puede bajar (antes, el navegador lo ignora)
    if (restore != null && list.scrollHeight > list.clientHeight) { list.scrollTop = restore; restore = null; }
  };
  let restore = clipScroll[key] || null;
  list.onscroll = () => { if (restore == null) clipScroll[key] = list.scrollTop; };
  fit();
  clipRO[key]?.disconnect();                                  // la lista anterior ya no está
  (clipRO[key] = new ResizeObserver(() => fit())).observe(list);
}
function bindMatchPick(box, items) {
  box.querySelectorAll(".clip-pickm").forEach(b => b.onclick = e => {
    e.preventDefault();
    const hs = items.filter(h => String(h.match_id) === b.dataset.m), all = hs.every(h => clipSel.has(clipKey(h)));
    hs.forEach(h => all ? clipSel.delete(clipKey(h)) : clipSel.add(clipKey(h)));
    renderClipsUI();
  });
}
const clipOrderSeg = () => `<div class="seg clip-order" id="coOrder">${[["best", "Mejores"], ["recent", "Por partida"]].map(([v, l]) =>
  `<button data-v="${v}"${clipOpts.order === v ? ' class="on"' : ""}>${l}</button>`).join("")}</div>`;
function renderClipsUI() {
  const box = $("#clips2d"), d = clipData;
  const prevList = box.querySelector(".clip-list.scroll");   // por dónde ibas (antes de volver a pintarla)
  if (prevList) clipScroll.c2 = prevList.scrollTop;
  if (!d.items.length) { box.innerHTML = `<div class="empty">Aún no hay momentos destacados con estos filtros. Se crean solos con cada demo (3 o más bajas, clutch o mucho daño en una ronda).</div>`; return; }
  const seg = (id, key, opts) => `<div class="seg" id="${id}">${opts.map(([v, l]) => `<button data-v="${v}"${clipOpts[key] === v ? ' class="on"' : ""}>${l}</button>`).join("")}</div>`;
  const sel = d.items.filter(h => clipSel.has(clipKey(h)));
  box.innerHTML = `
    <div class="clip-opts">
      <label class="clip-o"><span>Formato</span>${seg("coFmt", "fmt", [["16:9", "Horizontal 16:9"], ["9:16", "Vertical 9:16"]])}</label>
      <label class="clip-o"><span>Calidad</span>${seg("coQ", "q", [["2160", "4K (máxima)"], ["1080", "1080p"], ["720", "720p"]])}</label>
      <label class="clip-o"><span>Cámara</span>${seg("coCam", "cam", [["follow", "Seguirme"], ["full", "Mapa entero"]])}</label>
      <div class="clip-sw">
        <label class="switch"><input type="checkbox" id="coSlow"${clipOpts.slow ? " checked" : ""}> Cámara lenta en cada baja</label>
        <label class="switch"><input type="checkbox" id="coTitle"${clipOpts.title ? " checked" : ""}> Tarjeta de título antes de cada jugada</label>
        <label class="switch"><input type="checkbox" id="coNames"${clipOpts.names ? " checked" : ""}> Nombres de los jugadores</label>
        <label class="switch" title="Pit, larga, corta… el nombre de cada zona del mapa"><input type="checkbox" id="coZones"${clipOpts.zones ? " checked" : ""}> Nombres de las zonas</label>
        <label class="switch" title="Lo que dibujaste o anotaste en esa ronda de la Replay"><input type="checkbox" id="coMarks"${clipOpts.marks ? " checked" : ""}> Tus dibujos y notas de la Replay</label>
      </div>
    </div>
    <div class="clip-opts clip-enc">
      <label class="clip-o"><span>Codificador</span>
        <select id="coEnc"><option value="auto"${clipOpts.enc === "auto" ? " selected" : ""}>Automático (el mejor disponible)</option>
          ${ENCODERS.map(e => `<option value="${e.id}"${clipOpts.enc === e.id ? " selected" : ""}>${e.label}</option>`).join("")}</select>
        <small class="muted" id="coEncNote"></small>
        <button type="button" class="linkbtn" id="coDiag">Diagnóstico de codificadores</button></label>
      <label class="clip-o"><span>Color</span>${seg("coChroma", "chroma", [["444", "Completo 4:4:4"], ["420", "Compatible 4:2:0"]])}
        <small class="muted" id="coChromaHint"></small></label>
      <label class="clip-o"><span>Control de calidad</span>${seg("coRc", "rc", [["qp", "Calidad constante"], ["bitrate", "Tasa de bits"]])}</label>
      <label class="clip-o clip-rate"><span id="coRateLbl"></span>
        <input type="range" id="coRate"><small class="muted" id="coRateHint"></small></label>
      <label class="clip-o"><span>Puntos de salto</span>${seg("coGop", "gop", [["1", "Cada 1 s"], ["0.5", "Cada 0,5 s"], ["0", "Todos (editar)"]])}
        <small class="muted" id="coGopHint"></small></label>
      <div class="clip-o clip-dir"><span>Carpeta de los clips 2D <small class="muted">(las demás, en Configuración → Archivos guardados)</small></span>
        <code id="coDir" title="Los vídeos se guardan aquí directamente">…</code>
        <small><button type="button" class="linkbtn" id="coDirPick">Cambiar…</button> · <button type="button" class="linkbtn" id="coDirOpen">Abrir</button>
          · <button type="button" class="linkbtn" id="coDirReset">Por defecto</button></small></div>
    </div>
    <div class="clip-bar">
      <div class="clip-bar-l">${clipOrderSeg()}<span><b>${sel.length}</b> ${sel.length === 1 ? "jugada elegida" : "jugadas elegidas"} <span class="muted">· ${d.items.length} disponibles</span></span></div>
      <div class="clip-actions">
        <span class="clip-auto" title="Elige tus mejores jugadas de ese periodo (de todas tus partidas con demo) y crea el montaje">Montaje automático:
          ${AUTO_MONT.map(([k, l]) => `<button class="btn sm ghost" data-auto="${k}">${l}</button>`).join("")}</span>
        <button class="btn ghost" id="clTop">Elegir las 5 mejores</button>
        <button class="btn ghost" id="clNone">Quitar todas</button>
        <button class="btn primary" id="clMontage"${sel.length ? "" : " disabled"}>${sel.length > 1 ? `Crear montaje (${sel.length})` : "Crear clip"}</button>
      </div>
    </div>
    <div class="clip-list">${clipGroups(d.items).map(g => (g.m ? clipMatchHead(g) : "") + g.items.map(h => {
      const k = clipKey(h), on = clipSel.has(k);
      return `<label class="clip-it${on ? " on" : ""}" data-k="${k}">
        <input type="checkbox"${on ? " checked" : ""}>
        <span class="clip-big ${h.type}">${esc(MOM_LABEL(h).replace(" DAÑO", ""))}</span>
        <span class="clip-txt"><b>${esc(MAPS(h.map))} · ronda ${h.round}</b><small>${h.tags.map(esc).join(" · ")} · ${shortDate(h.played_at)}</small></span>
        <button class="btn clip-one" data-k="${k}" title="Crear y descargar solo esta jugada">⬇ Clip</button>
      </label>`;
    }).join("")).join("")}</div>
    <p class="aim-note">El vídeo se crea fotograma a fotograma (60 por segundo, sin saltos) y suele tardar menos que lo que dura. Puedes cambiar de pestaña o minimizar el navegador mientras tanto. Nada sale de tu PC.</p>`;
  const bindSeg = (id, key) => $("#" + id).onclick = e => { const b = e.target.closest("button"); if (!b) return; e.preventDefault(); clipOpts[key] = b.dataset.v; saveClipOpts(); $("#" + id).querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); };
  bindSeg("coFmt", "fmt"); bindSeg("coQ", "q"); bindSeg("coCam", "cam"); bindSeg("coRc", "rc"); bindSeg("coGop", "gop"); bindSeg("coChroma", "chroma");
  ["coFmt", "coQ", "coRc", "coGop", "coChroma"].forEach(id => $("#" + id).addEventListener("click", () => setTimeout(syncEncUI, 0)));
  $("#coEnc").onchange = e => { clipOpts.enc = e.target.value; saveClipOpts(); syncEncUI(); };
  $("#coDiag").onclick = e => { e.preventDefault(); runEncoderDiag(); };
  // Carpeta de los clips (el selector es el de Windows; puede quedar detrás de esta ventana un instante)
  const showDir = d => { const el = $("#coDir"); if (el && d) el.textContent = d; };
  const dirPost = u => fetch(u, { method: "POST" }).then(r => r.json());
  fetch("/api/clips/dir").then(r => r.json()).then(d => showDir(d.dir)).catch(() => { });
  $("#coDirPick").onclick = async () => {
    const b = $("#coDirPick"); b.disabled = true; b.textContent = "Elige la carpeta en la ventana de Windows…";
    try { const d = await dirPost("/api/clips/dir/choose"); showDir(d.dir); if (d.ok) toast("Los clips se guardarán en " + d.dir, 4000); }
    catch { toast("No se pudo abrir el selector de carpetas"); }
    b.disabled = false; b.textContent = "Cambiar…";
  };
  $("#coDirOpen").onclick = () => fetch("/api/clips/reveal", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  $("#coDirReset").onclick = async () => { const d = await dirPost("/api/clips/dir/reset"); showDir(d.dir); toast("Carpeta por defecto: " + d.dir, 4000); };
  $("#coRate").oninput = e => {
    if (clipOpts.rc === "qp") clipOpts.qp = +e.target.value; else clipOpts.mbps = +e.target.value;
    saveClipOpts(); syncEncUI(true);
  };
  syncEncUI();
  [["coSlow", "slow"], ["coTitle", "title"], ["coNames", "names"], ["coZones", "zones"], ["coMarks", "marks"]].forEach(([id, key]) => $("#" + id).onchange = e => { clipOpts[key] = e.target.checked; saveClipOpts(); });
  box.querySelectorAll(".clip-it input").forEach(cb => cb.onchange = () => {
    const k = cb.closest(".clip-it").dataset.k; cb.checked ? clipSel.add(k) : clipSel.delete(k); renderClipsUI();
  });
  box.querySelectorAll(".clip-one").forEach(b => b.onclick = e => { e.preventDefault(); e.stopPropagation(); startClipJob([d.items.find(h => clipKey(h) === b.dataset.k)]); });
  $("#clTop").onclick = () => { clipSel = new Set(d.items.slice(0, 5).map(clipKey)); renderClipsUI(); };
  $("#clNone").onclick = () => { clipSel.clear(); renderClipsUI(); };
  document.querySelectorAll("#clips2d [data-auto]").forEach(b => b.onclick = () => autoMontage(b.dataset.auto, "2d"));
  $("#clMontage").onclick = () => startClipJob(clipOrdered(d.items).filter(h => clipSel.has(clipKey(h))));
  $("#coOrder").onclick = e => { const b = e.target.closest("button"); if (!b) return; e.preventDefault(); clipOpts.order = b.dataset.v; saveClipOpts(); document.querySelectorAll(".clip-list").forEach(l => l.classList.remove("scroll")); clipScroll.c2 = clipScroll.c3 = 0; renderClipsUI(); };
  bindMatchPick(box, d.items);
  fitClipList(box.querySelector(".clip-list"), "c2");
  renderClips3D();
}

// Bloque «Codificación»: qué admite tu equipo a la resolución elegida, y el control deslizante de QP o Mbps
const encSupCache = new Map();
async function syncEncUI(onlyLabels) {
  const L = LAYOUTS[clipOpts.fmt], sc = (+clipOpts.q || 1080) / Math.min(L.W, L.H);
  const w = Math.round(L.W * sc), h = Math.round(L.H * sc), resTxt = +clipOpts.q >= 2160 ? "4K" : `${clipOpts.q}p`;
  const r = $("#coRate"); if (!r) return;
  // Control deslizante
  if (clipOpts.rc === "qp") {
    r.min = 8; r.max = 30; r.step = 1; r.value = clipOpts.qp || 16;
    $("#coRateLbl").textContent = `Calidad: QP ${r.value}`;
    $("#coRateHint").textContent = +r.value <= 12 ? "casi sin pérdida · archivos grandes" : +r.value <= 18 ? "muy alta (16 recomendado) · menos = mejor" : +r.value <= 24 ? "buena · archivos ligeros" : "baja · pueden verse bloques";
  } else {
    const def = AUTO_MBPS[clipOpts.q] || 16;
    r.min = 2; r.max = 100; r.step = 1; r.value = clipOpts.mbps || def;
    $("#coRateLbl").textContent = `Tasa de bits: ${r.value} Mbps`;
    $("#coRateHint").textContent = `≈ ${Math.round(r.value * 7.5)} MB por minuto · recomendado para ${resTxt}: ${def} Mbps`;
  }
  $("#coGopHint").textContent = clipOpts.gop === "0" ? "cada fotograma es un punto de salto: retroceder fotograma a fotograma y editar sin esperas (≈ 3–5 veces más peso)"
    : clipOpts.gop === "0.5" ? "saltos y retrocesos más precisos (algo más de peso)" : "saltar y retroceder al instante en cualquier reproductor";
  if (onlyLabels) return;
  // Qué codificadores funcionan aquí (se comprueba una vez por resolución)
  const key = `${w}x${h}`;
  if (!encSupCache.has(key)) encSupCache.set(key, encoderSupport(w, h, 60));
  const sup = await encSupCache.get(key);
  const sel = $("#coEnc"); if (!sel) return;
  [...sel.options].forEach(o => {
    const e = ENCODERS.find(x => x.id === o.value); if (!e) return;
    const s = sup[e.id] || {};
    o.disabled = !s.qp && !s.br;
    o.textContent = e.label + (o.disabled ? (e.native ? " (no disponible: falta ffmpeg o la tarjeta NVIDIA)" : ` (no disponible en ${resTxt} a 60 fps)`) : s.qp ? "" : " (solo tasa de bits)");
  });
  const cur = ENCODERS.find(x => x.id === clipOpts.enc), cs = cur ? sup[cur.id] || {} : null;
  // Color 4:4:4: solo con NVENC H.264/H.265 (WebCodecs y AV1 guardan siempre 4:2:0)
  const autoNv = clipOpts.enc === "auto" && (sup["nv-h264"] || {}).qp;
  const can444 = autoNv || (cur && cur.native && cur.native !== "av1" && (cs.qp || cs.br));
  $("#coChroma").querySelectorAll("button").forEach(b => { if (b.dataset.v === "444") { b.disabled = !can444; b.title = can444 ? "" : "Solo con H.264 o H.265 por NVENC"; } });
  $("#coChromaHint").textContent = !can444 ? "este codificador guarda el color a media resolución (4:2:0)"
    : clipOpts.chroma === "444" ? "color a resolución completa: trazos finos nítidos incluso en 1080p · para VLC y PC (móviles y redes: 4:2:0)"
      : "se reproduce en todas partes (móviles, WhatsApp, redes); el color fino pierde algo de detalle";
  $("#coEncNote").textContent = clipOpts.enc === "auto"
    ? `usará ${(["nv-h264", "h264-hw", "h264-sw", "hevc-hw"].map(id => ENCODERS.find(e => e.id === id)).find(e => (sup[e.id] || {}).qp || (sup[e.id] || {}).br) || ENCODERS[0]).label}`
    : cur ? (cs.qp || cs.br ? cur.note : `no funciona en ${resTxt}: se usará otro`) : "";
  // Calidad constante solo si el codificador la admite
  const qpBtn = $("#coRc button[data-v='qp']");
  const anyQp = clipOpts.enc === "auto" ? Object.values(sup).some(s => s.qp) : !!(cs && cs.qp);
  if (qpBtn) { qpBtn.disabled = !anyQp; qpBtn.title = anyQp ? "" : "Este codificador no admite calidad constante"; }
  if (!anyQp && clipOpts.rc === "qp") {   // no disponible aquí: se pasa a tasa de bits y se ve así
    clipOpts.rc = "bitrate"; saveClipOpts();
    $("#coRc").querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.v === "bitrate"));
    syncEncUI(true);
  }
}

// Diagnóstico: qué acepta el codificador de ESTE navegador (cada Chrome y cada tarjeta anuncian cosas distintas).
// Además de preguntar (isConfigSupported), intenta codificar de verdad 10 fotogramas con la tarjeta gráfica.
async function runEncoderDiag() {
  const studio = $("#clipStudio");
  studio.hidden = false;
  studio.innerHTML = `<div class="cs-head"><h3>Diagnóstico de codificadores</h3><button class="btn ghost" id="dgClose">Cerrar</button></div><div class="cs-status" id="dgBody">Probando…</div>`;
  $("#dgClose").onclick = () => { studio.hidden = true; };
  const body = $("#dgBody");
  const nv = await (async () => { nvCapsP = null; try { return await (await fetch("/api/clip-enc/caps?refresh=1")).json(); } catch { return {}; } })();
  const nvTxt = !nv.ffmpeg ? `<span class="down">✗</span> no encuentro ffmpeg`
    : Object.entries(nv.encoders || {}).map(([k, v]) => `${{ h264: "H.264", hevc: "H.265", av1: "AV1" }[k]} ${v.ok ? `<span class="up">✓</span>${v.c444 ? " (también 4:4:4)" : ""}` : `<span class="down">✗</span>`}`).join(" · ");
  const nvLine = `<p><b>Tarjeta gráfica por ffmpeg (NVENC), la que se usa en «Automático»:</b> ${nvTxt}</p>`;
  if (typeof VideoEncoder !== "function") { body.innerHTML = nvLine + `<p class="muted">Este navegador no tiene WebCodecs (VideoEncoder).</p>`; return; }
  const sizes = [[1280, 720], [1920, 1080], [3840, 2160]], rows = [];
  for (const e of ENCODERS.filter(x => !x.native)) for (const [w, h] of sizes) {
    const cells = [];
    for (const fps of [60, 30]) for (const rc of ["qp", "bitrate"]) {
      let ok = false;
      for (const codec of encCodecs(e.fam, w, h)) {
        try { if ((await VideoEncoder.isConfigSupported(encCfg(e, codec, w, h, fps, rc, 16))).supported) { ok = true; break; } } catch { }
      }
      cells.push(ok);
    }
    rows.push({ e, w, h, cells });
  }
  // Prueba real con la tarjeta: 10 fotogramas a 1280×720
  const real = {};
  for (const e of ENCODERS.filter(x => x.hw === "prefer-hardware")) {
    let n = 0, err = null;
    try {
      const enc = new VideoEncoder({ output: () => n++, error: x => err = x.message });
      enc.configure({ codec: encCodecs(e.fam, 1280, 720)[0], width: 1280, height: 720, framerate: 30, bitrate: 4e6, hardwareAcceleration: "prefer-hardware", ...(e.fam === "hevc" ? { hevc: { format: "hevc" } } : { avc: { format: "avc" } }) });
      const c = new OffscreenCanvas(1280, 720), g = c.getContext("2d");
      for (let i = 0; i < 10; i++) { g.fillStyle = `hsl(${i * 30} 70% 50%)`; g.fillRect(0, 0, 1280, 720); const f = new VideoFrame(c, { timestamp: i * 33333 }); enc.encode(f, { keyFrame: i === 0 }); f.close(); }
      await enc.flush(); enc.close();
    } catch (x) { err = x.message || String(x); }
    real[e.id] = err ? `falla: ${err}` : `${n} de 10 fotogramas ✓`;
  }
  const mark = v => v ? `<span class="up">✓</span>` : `<span class="down">✗</span>`;
  const anyHw = rows.some(r => r.e.hw === "prefer-hardware" && r.cells.some(Boolean));
  body.innerHTML = nvLine + `<p class="muted">Codificadores del navegador (WebCodecs), de reserva:</p>
    <div class="table-wrap"><table><thead><tr><th>Codificador</th><th>Resolución</th><th class="n">60 fps · calidad constante</th><th class="n">60 fps · tasa de bits</th><th class="n">30 fps · calidad constante</th><th class="n">30 fps · tasa de bits</th></tr></thead><tbody>
      ${rows.map(r => `<tr><td>${esc(r.e.label)}</td><td>${r.h >= 2160 ? "4K" : r.h + "p"}</td>${r.cells.map(v => `<td class="n">${mark(v)}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div>
    <p><b>Prueba real con la tarjeta gráfica (720p):</b> ${Object.entries(real).map(([k, v]) => `${esc(ENCODERS.find(e => e.id === k).label)}: ${esc(v)}`).join(" · ")}</p>
    <p class="muted">${esc(navigator.userAgent.match(/(Chrome|Edg)\/[\d.]+/g)?.join(" ") || navigator.userAgent)}</p>
    ${anyHw ? "" : `<div class="gr-tip">Tu navegador no deja usar la tarjeta gráfica para codificar vídeo. Suele ser por una de estas dos cosas:
      <ol><li>En Chrome: <b>Configuración → Sistema → «Usar aceleración por hardware cuando esté disponible»</b> tiene que estar activado (y reiniciar Chrome).</li>
      <li>Escribe <code>chrome://gpu</code> en la barra de direcciones y mira la línea <b>«Video Encode»</b>: si pone «Software only» o «Disabled», Chrome tiene la tarjeta bloqueada para vídeo (a veces se arregla actualizando el controlador de NVIDIA).</li></ol>
      Mientras tanto, el codificador por procesador funciona igual de bien, solo que más lento.</div>`}`;
}

async function startClipJob(moments) {
  if (!moments.length) return;
  if (clipJob) { toast("Ya se está creando un vídeo"); return; }
  if (!window.Replay?.engine) { toast("La Replay aún no está lista"); return; }
  const studio = $("#clipStudio");
  studio.hidden = false;
  studio.innerHTML = `
    <div class="cs-head"><h3>${moments.length > 1 ? `Montaje de ${moments.length} jugadas` : `Clip · ${esc(MAPS(moments[0].map))} ronda ${moments[0].round}`}</h3>
      <button class="btn ghost" id="csCancel">Cancelar</button></div>
    <div class="cs-stage ${clipOpts.fmt === "9:16" ? "v" : "h"}"><canvas id="csCanvas"></canvas></div>
    <div class="cs-prog"><i id="csFill"></i></div>
    <div class="cs-status" id="csStatus">Empezando…</div>`;
  studio.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "nearest" });
  const job = clipJob = { cancelled: false };
  $("#csCancel").onclick = () => { job.cancelled = true; };
  const m0 = moments[0];   // nombre del archivo en la carpeta de clips
  window.__clipName = moments.length > 1 ? `cs2-mejores-momentos-${isoDay(new Date())}`
    : `cs2-${MAPS(m0.map).toLowerCase()}-ronda${m0.round}-${MOM_LABEL(m0).toLowerCase().replace(/\s+/g, "")}`;
  // «Guardar como»: se elige antes de crear el vídeo; se crea en la carpeta de clips 2D y al acabar se mueve ahí
  let dest = null;
  try {
    $("#csStatus").textContent = "Elige dónde guardarlo en la ventana de Windows…";
    const a = await askSaveAs("clips2d", window.__clipName + ".mp4");
    if (a.cancelled) { clipJob = null; studio.innerHTML = `<div class="cs-status">No se ha creado el clip.</div>`; setTimeout(() => { studio.hidden = true; }, 1500); return; }
    dest = a.path || null;
  } catch (e) { $("#csStatus").textContent = "No se pudo abrir la ventana de Windows: " + (e.message || e); clipJob = null; return; }
  if (job.cancelled) { clipJob = null; studio.hidden = true; return; }
  let res;
  try {
    res = await renderClips(moments, {
      canvas: $("#csCanvas"), isCancelled: () => job.cancelled,
      onProgress: p => { const f = $("#csFill"); if (f) f.style.width = (100 * p).toFixed(1) + "%"; },
      onStatus: s => { const el = $("#csStatus"); if (el) el.textContent = s; },
    });
  } catch (e) {
    $("#csStatus").textContent = "No se pudo crear el vídeo: " + (e.message || e);
    clipJob = null; return;
  }
  clipJob = null;
  if (!res) { studio.innerHTML = `<div class="cs-status">Grabación cancelada.</div>`; setTimeout(() => { studio.hidden = true; }, 1500); return; }
  if (!res.savedName && res.blob) {   // modo de reserva (vídeo hecho en el navegador): también a la carpeta
    $("#csStatus").textContent = "Guardando en tu carpeta de clips…";
    try {
      const r = await fetch(`/api/clips/save?name=${encodeURIComponent(window.__clipName + "." + res.ext)}`, { method: "POST", body: res.blob });
      const d = await r.json();
      if (!r.ok) throw new Error(d.message || r.status);
      Object.assign(res, { savedName: d.name, savedPath: d.path, size: d.size, url: `/api/clips/file?name=${encodeURIComponent(d.name)}` });
    } catch (e) { $("#csStatus").textContent = "No se pudo guardar el vídeo en la carpeta: " + (e.message || e); return; }
  }
  if (dest && res.savedPath) {   // a donde elegiste en «Guardar como»
    try {
      const r = await fetch("/api/saves/place", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "clips2d", src: res.savedPath, dest }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.message || r.status);
      Object.assign(res, { savedName: d.name, savedPath: d.path, size: d.size });
    } catch (e) { toast("El vídeo se quedó en la carpeta de clips: no se pudo mover (" + (e.message || e) + ")", 7000); }
  }
  if (res.savedPath) {   // música de fondo (Configuración → Clips)
    try {
      const o = await api("/api/clips/opciones");
      if (o.musica_on && o.ffmpeg) {
        const st = $("#csStatus"); if (st) st.textContent = "Añadiendo la música…";
        const r = await fetch("/api/clips/musica/aplicar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: res.savedPath }) }).then(r => r.json());
        if (!r.ok) toast("No se pudo añadir la música: el clip queda sin ella", 5000);
      }
    } catch { }
  }
  if (res.savedPath) res.url = savedUrl(res.savedPath);
  const mb = dec(res.size / 1048576, 1);
  studio.innerHTML = `
    <div class="cs-head"><h3>¡Listo! <small class="muted">${res.seconds} s · ${mb} MB · ${res.ext.toUpperCase()}${res.enc ? ` · ${esc(res.enc)} · ${res.qp != null ? `QP ${res.qp}` : `${res.mbps} Mbps`} · ${res.keys} puntos de salto` : ""}</small></h3>
      <button class="btn ghost" id="csClose">Cerrar</button></div>
    <div class="cs-stage ${clipOpts.fmt === "9:16" ? "v" : "h"}"><video src="${res.url}" controls autoplay muted playsinline></video></div>
    <p class="aim-note" id="csNoPrev" hidden>Este vídeo no se puede ver aquí (p. ej. H.265 con color 4:4:4 en la app de escritorio), pero VLC sí: ábrelo desde la carpeta.</p>
    <div class="cs-done"><button class="btn primary" id="csReveal">📂 Mostrar en la carpeta</button>${window.Discord ? Discord.button("csDiscord") : ""}
      <span class="muted">Guardado en ${esc(res.savedPath)}</span>
      ${res.ext === "webm" ? `<span class="aim-note" style="margin:0">Tu navegador solo graba WebM: se ve en Chrome, VLC y Discord; para WhatsApp o Instagram conviértelo a MP4.</span>` : ""}</div>`;
  $("#csClose").onclick = () => { studio.hidden = true; };
  $("#csReveal").onclick = () => revealSaved(res.savedPath);
  const dc = $("#csDiscord"); if (dc) dc.onclick = () => Discord.sendFile(res.savedPath, clipDiscordText(moments));
  studio.querySelector("video").onerror = e => { e.target.closest(".cs-stage").hidden = true; $("#csNoPrev").hidden = false; };
  toast(`Vídeo guardado: ${res.savedName}`, 5000);
}

// =====================================================================
// Clips 3D: CS2 reproduce tu demo en el tick de la jugada (en modo herramientas -tools, mandando los
// comandos por VConsole) y OBS graba la pantalla del juego. Solo con CS2 cerrado o en el menú.
// =====================================================================
const C3_KEY = "cs2fp.clip3d";
let c3Recheck = null;
const c3Opts = Object.assign({ hud: "full", fps: "60", cuts: "auto" }, (() => { try { return JSON.parse(localStorage.getItem(C3_KEY) || "{}"); } catch { return {}; } })());
let c3Check = null, c3Poll = null;

async function loadClips3D() {
  const box = $("#clips3d"); if (!box) return;
  try { c3Check = await api("/api/clip3d/check"); } catch { box.innerHTML = `<div class="empty">No se pudo comprobar OBS ni CS2.</div>`; return; }
  renderClips3D();
  if (c3Check.job && c3Check.job.state === "running") c3Watch();
}

function renderClips3D() {
  const box = $("#clips3d"), c = c3Check, d = clipData;
  if (!box || !c) return;
  const prevList = box.querySelector(".clip-list.scroll");
  if (prevList) clipScroll.c3 = prevList.scrollTop;
  const ok = v => v ? `<span class="up">✓</span>` : `<span class="down">✗</span>`;
  const o = c.obs, cs = c.cs2;
  const obsTxt = !o.installed ? `${ok(false)} OBS Studio no está instalado (gratis en obsproject.com)`
    : !o.ws_enabled ? `${ok(false)} OBS: activa <b>Herramientas → Configuración del servidor WebSocket → «Habilitar servidor WebSocket»</b> (una sola vez)`
      : o.ok ? `${ok(true)} OBS ${esc(o.version || "")} conectado`
        : o.busy ? `${ok(true)} OBS se está abriendo o cerrando…`
        : o.running ? `${ok(false)} OBS abierto pero no responde${o.error ? ": " + esc(o.error) : ""}`
          : `${ok(true)} OBS cerrado: la app lo abrirá al grabar (minimizado) y lo cerrará al acabar`;
  const csTxt = !cs.installed ? `${ok(false)} no encuentro CS2`
    : cs.in_match ? `${ok(false)} estás en una partida: graba cuando acabes`
      : cs.console ? `${ok(true)} CS2 abierto en modo herramientas y preparado`
        : cs.running ? `${ok(false)} CS2 está abierto en modo normal: ciérralo tú y la app lo abrirá en modo herramientas al grabar`
          : `${ok(true)} CS2 cerrado (la app lo abrirá por Steam al grabar)`;
  const ready = o.installed && o.ws_enabled && cs.installed && !cs.in_match && !(cs.running && !cs.console) && c.steam;
  // La misma lista que Clips 2D. Si la demo ya no está en el disco, se descarga de Valve al grabar; las que
  // no tienen demo (partidas solo de la GSI o que Valve ya borró) salen, pero no se pueden grabar.
  const valve = new Set(c.valve || []), local = new Set(c.demos || []);
  const can = h => local.has(h.match_id) || valve.has(h.match_id);
  const items = d?.items || [];
  const sel = clipOrdered(items).filter(h => clipSel.has(clipKey(h)) && can(h));
  const nDl = new Set(sel.filter(h => !local.has(h.match_id)).map(h => h.match_id)).size;
  $("#c3Tag").textContent = `con CS2 y OBS · ${items.filter(can).length} de ${items.length} jugadas con demo`;
  clearTimeout(c3Recheck);   // OBS a medio abrir o cerrar: se vuelve a mirar sola
  if (c.obs.busy) c3Recheck = setTimeout(() => { if ($("#clips3d")) loadClips3D(); }, 3000);
  box.innerHTML = `
    <div class="c3-check">
      <div>${obsTxt}</div>
      <div>${csTxt}</div>
      <div>${ok(c.steam)} Steam ${c.steam ? "abierto" : "cerrado: ábrelo antes de grabar"}</div>
      <div>${ok(c.ffmpeg)} ffmpeg ${c.ffmpeg ? "(une las jugadas en un MP4)" : "no encontrado: cada jugada queda como la guarda OBS"}</div>
      <button type="button" class="linkbtn" id="c3Re">Volver a comprobar</button>
    </div>
    <div class="clip-opts">
      <label class="clip-o"><span>Interfaz del juego</span><div class="seg" id="c3Hud">
        <button data-v="full"${c3Opts.hud === "full" ? ' class="on"' : ""}>Completa</button>
        <button data-v="killfeed"${c3Opts.hud === "killfeed" ? ' class="on"' : ""}>Solo bajas (killfeed)</button></div></label>
      <label class="clip-o"><span>Formato <small class="muted">(el mismo que en Clips 2D)</small></span><div class="seg" id="c3Fmt">
        ${[["16:9", "Horizontal 16:9"], ["9:16", "Vertical 9:16"]].map(([v, l]) => `<button data-v="${v}"${clipOpts.fmt === v ? ' class="on"' : ""}>${l}</button>`).join("")}</div></label>
      <label class="clip-o"><span>Calidad <small class="muted">(la misma que en Clips 2D)</small></span><div class="seg" id="c3Q">
        ${[["2160", "4K"], ["1080", "1080p"], ["720", "720p"]].map(([v, l]) => `<button data-v="${v}"${clipOpts.q === v ? ' class="on"' : ""}>${l}</button>`).join("")}</div></label>
      <label class="clip-o"><span>Duración</span><div class="seg" id="c3Cuts">
        <button data-v="auto"${c3Opts.cuts !== "full" ? ' class="on"' : ""} title="Salta los ratos sin nada entre baja y baja">Con cortes (solo lo importante)</button>
        <button data-v="full"${c3Opts.cuts === "full" ? ' class="on"' : ""} title="La jugada seguida, sin saltos">Completo</button></div></label>
      <label class="clip-o"><span>Fotogramas</span><div class="seg" id="c3Fps">
        ${[["60", "60 fps"], ["30", "30 fps"]].map(([v, l]) => `<button data-v="${v}"${c3Opts.fps === v ? ' class="on"' : ""}>${l}</button>`).join("")}</div></label>
      ${clipOpts.fmt === "9:16" ? `<p class="muted" style="margin:0;font-size:.85em">En vertical, CS2 se graba igual que en horizontal (16:9) y OBS recorta la franja central 9:16, el formato de TikTok, Reels y Shorts: lo de los lados (radar, killfeed, munición) queda fuera. Para que el recorte salga nítido, CS2 se abre siempre a la máxima resolución que admite tu monitor. El vídeo sale a ${({ 2160: "2160×3840", 1080: "1080×1920", 720: "720×1280" })[clipOpts.q] || "1080×1920"}.</p>` : ""}
      ${clipOpts.q === "2160" ? `<p class="muted" style="margin:0;font-size:.85em">Windows no deja abrir la ventana de CS2 más grande que tu monitor: en 4K, CS2 se ve a la resolución del monitor y OBS la amplía a 4K.</p>` : ""}
    </div>
    ${items.length ? `
    <div class="clip-bar">
      <div class="clip-bar-l">${clipOrderSeg().replace('id="coOrder"', 'id="c3Order"')}<span><b>${sel.length}</b> ${sel.length === 1 ? "jugada elegida" : "jugadas elegidas"} con demo <span class="muted">· se eligen en la lista de Clips 2D</span>${nDl ? ` <span class="muted">${nDl === 1 ? "· 1 demo se descargará de Valve al empezar" : `· ${nDl} demos se descargarán de Valve al empezar`}</span>` : ""}</span></div>
      <div class="clip-actions"><button class="btn primary" id="c3Montage"${sel.length && ready ? "" : " disabled"}>${sel.length > 1 ? `Grabar montaje 3D (${sel.length})` : "Grabar clip 3D"}</button></div>
    </div>
    <div class="clip-list">${clipGroups(items).map(g => (g.m ? clipMatchHead(g) : "") + g.items.map(h => `<div class="clip-it c3-it">
        <span class="clip-big ${h.type}">${esc(MOM_LABEL(h).replace(" DAÑO", ""))}</span>
        <span class="clip-txt"><b>${esc(MAPS(h.map))} · ronda ${h.round}</b><small>${h.tags.map(esc).join(" · ")} · ${shortDate(h.played_at)}${
          local.has(h.match_id) ? "" : valve.has(h.match_id) ? ` <span title="Ya no está en el disco: se descarga de los servidores de Valve al grabar">· demo en Valve</span>` : ` <span>· sin demo</span>`}</small></span>
        <button class="btn c3-one" data-k="${clipKey(h)}"${ready && can(h) ? "" : " disabled"}${can(h) ? "" : ' title="Esta partida no tiene demo: solo se puede hacer en 2D"'}>🎥 Grabar 3D</button></div>`).join("")).join("")}</div>`
      : `<div class="empty">Aún no hay momentos destacados con estos filtros.</div>`}
    <p class="aim-note">La app abre CS2 por Steam en su modo oficial de herramientas (<code>-tools</code>, necesita el DLC gratuito «Counter-Strike 2 Workshop Tools»), con la ventana del juego a la calidad elegida y sin el Asset Browser, le manda los comandos por VConsole, carga la demo en el instante de la jugada, pone la cámara en ti y OBS graba en tiempo real con la escena «CS2 STATS» (se crea sola; tus escenas no se tocan).
      Mientras graba, OBS se pone a esa resolución y a los fotogramas elegidos, tu micrófono y el audio del escritorio se silencian (el clip lleva solo el sonido de CS2) y CS2 suena aunque esté en segundo plano; al acabar todo vuelve a como estaba. El sonido se normaliza al guardar.
      No inyecta nada ni toca la memoria o los archivos de CS2. En modo herramientas no se pueden jugar partidas oficiales, así que al acabar la app cierra CS2 con normalidad. Mientras graba, no uses el ratón ni el teclado en CS2. El vídeo final va a tu carpeta de clips.</p>`;
  $("#c3Re").onclick = () => { box.querySelector(".c3-check").style.opacity = .5; loadClips3D(); };
  $("#c3Fmt").onclick = e => { const b = e.target.closest("button"); if (!b) return; clipOpts.fmt = b.dataset.v; saveClipOpts(); renderClipsUI(); };
  $("#c3Q").onclick = e => { const b = e.target.closest("button"); if (!b) return; clipOpts.q = b.dataset.v; saveClipOpts(); renderClips3D(); };
  $("#c3Fps").onclick = e => { const b = e.target.closest("button"); if (!b) return; c3Opts.fps = b.dataset.v; try { localStorage.setItem(C3_KEY, JSON.stringify(c3Opts)); } catch { } renderClips3D(); };
  $("#c3Cuts").onclick = e => { const b = e.target.closest("button"); if (!b) return; c3Opts.cuts = b.dataset.v; try { localStorage.setItem(C3_KEY, JSON.stringify(c3Opts)); } catch { } renderClips3D(); };
  $("#c3Hud").onclick = e => { const b = e.target.closest("button"); if (!b) return; c3Opts.hud = b.dataset.v; try { localStorage.setItem(C3_KEY, JSON.stringify(c3Opts)); } catch { } renderClips3D(); };
  box.querySelectorAll(".c3-one").forEach(b => b.onclick = () => startClip3D([items.find(h => clipKey(h) === b.dataset.k)]));
  fitClipList(box.querySelector(".clip-list"), "c3");
  const mb = $("#c3Montage"); if (mb) mb.onclick = () => startClip3D(sel);
  const co = $("#c3Order"); if (co) co.onclick = e => { const b = e.target.closest("button"); if (!b) return; clipOpts.order = b.dataset.v; saveClipOpts(); document.querySelectorAll(".clip-list").forEach(l => l.classList.remove("scroll")); clipScroll.c2 = clipScroll.c3 = 0; renderClipsUI(); };
  bindMatchPick(box, items);
}

async function startClip3D(moments) {
  const studio = $("#c3Studio");
  studio.hidden = false;
  studio.innerHTML = `<div class="cs-head"><h3>${moments.length > 1 ? `Montaje 3D de ${moments.length} jugadas` : `Clip 3D · ${esc(MAPS(moments[0].map))} ronda ${moments[0].round}`}</h3>
      <button class="btn ghost" id="c3Cancel">Cancelar</button></div>
    <div class="cs-prog"><i id="c3Fill"></i></div><div class="cs-status" id="c3Status">Calculando los instantes de cada jugada…</div>`;
  studio.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "nearest" });
  $("#c3Cancel").onclick = () => fetch("/api/clip3d/cancel", { method: "POST" });
  let items;
  try {   // mismos tramos que el clip 2D (unos segundos antes de tu primera baja hasta poco después de la última)
    items = [];
    for (const h of moments) {
      const s = await clipSegment(h, () => { $("#c3Status").textContent = "Preparando la repetición de la partida…"; });
      // «Completo» llega hasta tu última baja aunque pase de 60 s (el tope del 2D dejaba fuera bajas tardías)
      items.push({ match_id: h.match_id, round: h.round, t0: Math.round(s.t0), t1: Math.round(c3Opts.cuts === "full" ? s.t1full : s.t1),
                   pov: h.me === false && s.me ? s.me.name : null,   // otro jugador (Buscador de jugadas)
                   cuts: c3Opts.cuts === "full" ? null : clipCuts(s),   // tramos importantes (o la jugada entera)
                   title: MOM_LABEL(h), sub: (h.tags || []).join(" · ") });   // textos (Configuración → Clips)
    }
  } catch (e) { $("#c3Status").textContent = "No se pudo preparar: " + (e.message || e); return; }
  const m0 = moments[0];
  const name = (moments.length > 1 ? `cs2-3d-mejores-momentos-${isoDay(new Date())}`
    : `cs2-3d-${MAPS(m0.map).toLowerCase()}-ronda${m0.round}-${MOM_LABEL(m0).toLowerCase().replace(/\s+/g, "")}`) + (clipOpts.fmt === "9:16" ? "-vertical" : "");
  let dest = null;
  try {
    $("#c3Status").textContent = "Elige dónde guardarlo en la ventana de Windows…";
    const a = await askSaveAs("clips3d", name + ".mp4");
    if (a.cancelled) { studio.innerHTML = `<div class="cs-status">No se ha grabado el clip.</div>`; setTimeout(() => { studio.hidden = true; }, 1500); return; }
    dest = a.path || null;
  } catch (e) { $("#c3Status").textContent = "No se pudo abrir la ventana de Windows: " + (e.message || e); return; }
  const r = await fetch("/api/clip3d/start", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items, name, hud: c3Opts.hud, q: clipOpts.q, fps: c3Opts.fps, fmt: clipOpts.fmt, dest }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { $("#c3Status").textContent = j.message || "No se pudo empezar"; return; }
  c3Watch();
}

function c3Watch() {
  clearInterval(c3Poll);
  const studio = $("#c3Studio");
  if (studio.hidden || !$("#c3Status")) {
    studio.hidden = false;
    studio.innerHTML = `<div class="cs-head"><h3>Clip 3D</h3><button class="btn ghost" id="c3Cancel">Cancelar</button></div>
      <div class="cs-prog"><i id="c3Fill"></i></div><div class="cs-status" id="c3Status">…</div>`;
    $("#c3Cancel").onclick = () => fetch("/api/clip3d/cancel", { method: "POST" });
  }
  c3Poll = setInterval(async () => {
    let s; try { s = await api("/api/clip3d/status"); } catch { return; }
    if (!s || !s.state) return;
    const f = $("#c3Fill"); if (f) f.style.width = (100 * (s.pct || 0)).toFixed(1) + "%";
    const st = $("#c3Status"); if (st) st.textContent = s.error ? `${s.step}: ${s.error}` : s.step;
    if (s.state === "running") return;
    clearInterval(c3Poll);
    if (s.state === "done") {
      const mb = dec(s.size / 1048576, 1);
      studio.innerHTML = `<div class="cs-head"><h3>¡Listo! <small class="muted">${s.seconds} s de trabajo · ${mb} MB</small></h3><button class="btn ghost" id="c3Close">Cerrar</button></div>
        <div class="cs-stage h"><video src="${savedUrl(s.path)}" controls muted playsinline></video></div>
        <p class="aim-note" id="c3NoPrev" hidden>Este vídeo no se puede ver aquí, pero VLC sí: ábrelo desde la carpeta.</p>
        <div class="cs-done"><button class="btn primary" id="c3Reveal">📂 Mostrar en la carpeta</button>${window.Discord ? Discord.button("c3Discord") : ""}<span class="muted">Guardado en ${esc(s.path)}</span></div>`;
      $("#c3Close").onclick = () => { studio.hidden = true; };
      $("#c3Reveal").onclick = () => revealSaved(s.path);
      const dc3 = $("#c3Discord"); if (dc3) dc3.onclick = () => Discord.sendFile(s.path, clipDiscordText(moments));
      studio.querySelector("video").onerror = e => { e.target.closest(".cs-stage").hidden = true; $("#c3NoPrev").hidden = false; };
      toast(`Vídeo 3D guardado: ${s.name}`, 5000);
    } else {
      const c = $("#c3Cancel"); if (c) { c.textContent = "Cerrar"; c.onclick = () => { studio.hidden = true; }; }
    }
    loadClips3D();
  }, 700);
}

// ---------------------------------------------------------------- arranque
let clipsDirty = true;
if (location.hash === "#clips") loadClips();
