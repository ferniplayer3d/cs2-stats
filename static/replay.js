// =====================================================================
// Repetición 2D (pestaña Replay)
// Canvas a 60 fps interpolando las muestras de la demo (16 por segundo).
// Inspirado en los visores 2D de op.gg, cs2-replays y CS Demo Manager:
// movimiento y mirada, vida/armadura/equipo, granadas con trayectoria y efectos,
// bomba, killfeed, trazadores, línea de tiempo con marcas, velocidad, zoom y seguir jugador.
// =====================================================================
(() => {
  const TR = 64;                       // ticks por segundo
  const ROUND_TIME = 115, BOMB_TIME = 40;
  const COL = { T: "#f0a83a", CT: "#5aa2ff" };
  // Color del tema (Apariencia) para resaltar al jugador; se recalcula al cambiarlo
  let themeCache = {};
  window.addEventListener("cs2fp:theme", () => { themeCache = {}; });
  const meCol = (v, def) => themeCache[v] || (themeCache[v] = (() => {
    const t = getComputedStyle(document.documentElement).getPropertyValue(v).trim();
    return t ? `rgb(${t})` : def;
  })());
  const NADE_COL = { smoke: "#cfd6e0", flash: "#ffffff", he: "#ff5d4d", molotov: "#ff8a1f", decoy: "#9aa3ad" };
  const REASON = {
    t_killed: "Todos los T eliminados", ct_killed: "Todos los CT eliminados", bomb_defused: "Bomba desactivada",
    bomb_exploded: "La bomba explotó", target_bombed: "La bomba explotó", time_ran_out: "Se acabó el tiempo",
    target_saved: "Se acabó el tiempo", t_surrender: "Los T se rindieron", ct_surrender: "Los CT se rindieron",
  };
  const SPEEDS = [0.25, 0.5, 1, 2, 4, 8];
  const TOGGLES = [["names", "Nombres"], ["cones", "Visión"], ["tracers", "Disparos"], ["nades", "Granadas"], ["deaths", "Muertes"], ["zones", "Zonas del mapa"], ["marks", "Dibujos y notas"], ["wp", "Probabilidad de victoria"], ["auto", "Ronda siguiente sola"]];
  // Pizarra: dibujos y notas por ronda (se guardan en la app y salen también en los clips 2D)
  const INK = [["#c77dff", "Morado"], ["#fed700", "Amarillo"], ["#ff4d4d", "Rojo"], ["#4dd8ff", "Azul"], ["#ffffff", "Blanco"]];
  const TOOLS = [["move", "✋", "Mover y seguir jugadores (M)"], ["pen", "✏️", "Lápiz (D)"], ["arrow", "➚", "Flecha (F)"], ["circle", "◯", "Círculo (C)"], ["note", "📝", "Nota de texto en este momento (T)"]];
  const NOTE_BEFORE = 1, NOTE_AFTER = 6;   // segundos que se ve una nota alrededor de su momento
  const OPT_KEY = "cs2fp.replayOpts";

  const S = {
    list: [], meta: null, mid: null, n: null, rd: null, cache: new Map(), tick: 0, playing: false, speed: 1,
    cam: { x: 512, y: 512, z: 1 }, follow: null, layer: "", imgs: {}, lastT: 0, lastPanel: 0, inited: false, visible: false,
    notes: [], marks: [], noteRounds: new Set(), tool: "move", ink: INK[0][0], drawing: null, undo: [],
    opts: Object.assign({ names: true, cones: true, tracers: true, nades: true, deaths: true, zones: true, marks: true, wp: true, auto: true },
      (() => { try { return JSON.parse(localStorage.getItem(OPT_KEY) || "{}"); } catch { return {}; } })()),
  };
  const $ = s => document.querySelector(s);
  const cv = () => $("#rpCanvas");
  const fmtT = s => { s = Math.max(0, Math.ceil(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  const lerp = (a, b, t) => a + (b - a) * t;
  const lerpAng = (a, b, t) => { let d = ((b - a + 540) % 360) - 180; return a + d * t; };

  // ---------------------------------------------------------- datos
  async function loadList() {
    S.list = await api("/api/replay/matches");
    const sel = $("#rpMatch");
    if (!S.list.length) {
      sel.innerHTML = "";
      msg("Aún no hay partidas con repetición. Se crean solas al importar cada demo (la app descarga tus demos tras cada partida).");
      return;
    }
    sel.innerHTML = S.list.map(m => `<option value="${m.id}">${new Date(m.played_at).toLocaleDateString("es-ES", { day: "numeric", month: "short" })} · ${esc(MAPS(m.map))} ${m.my_score}–${m.enemy_score} (${{ W: "V", L: "D", T: "E" }[m.result] && (I18N.lang === "es" ? { W: "V", L: "D", T: "E" } : { W: "W", L: "L", T: "D" })[m.result] || "?"})${m.ready ? "" : " · se preparará al abrirla"}</option>`).join("");
    if (S.mid) sel.value = String(S.mid);   // la lista se rehace: que siga marcada la partida abierta
    sel.onchange = () => openMatch(+sel.value);
    if (!S.mid || !S.list.some(m => m.id === S.mid)) openMatch(S.list[0].id);
  }

  function msg(t) { const m = $("#rpMsg"); m.hidden = !t; m.innerHTML = t || ""; if (t) { $("#rpStage").hidden = true; $("#rpControls").hidden = true; } }

  async function openMatch(id, wantRound, opts = {}) {
    S.mid = id; S.meta = null; S.rd = null; S.cache.clear(); pause();
    $("#rpMatch").value = String(id);
    msg(`<span class="heat-loading" style="margin:0">Preparando la repetición: leyendo la demo (unos 15 segundos la primera vez)…</span>`);
    let m;
    for (let i = 0; i < 90; i++) {
      m = await api(`/api/replay/${id}`);
      if (S.mid !== id) return;
      if (m.ready || m.error) break;
      await new Promise(r => setTimeout(r, 1500));
    }
    if (!m.ready) { msg(m.error ? `No se pudo crear la repetición: ${esc(m.error)}` : "La repetición tarda más de lo normal; vuelve a intentarlo en un momento."); return; }
    S.meta = m;
    loadImages(m);
    await loadMarks(id);
    if (S.mid !== id) return;
    msg("");
    $("#rpStage").hidden = false; $("#rpControls").hidden = false;
    renderRounds();
    const ly = $("#rpLayer");
    ly.hidden = m.layers.length < 2;
    ly.innerHTML = m.layers.map(l => `<button data-l="${l}"${l === S.layer ? ' class="on"' : ""}>${l ? "Piso inferior" : "Piso superior"}</button>`).join("");
    ly.onclick = e => { const b = e.target.closest("button"); if (b) { S.layer = b.dataset.l; S.autoLayer = false; ly.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); } };
    S.layer = ""; S.autoLayer = true;
    // Desde «Mejores momentos»: la ronda que contiene ese instante (por si la numeración difiere), ya en su sitio
    let rn = wantRound || 1;
    if (opts.tick != null) {
      const hit = m.rounds.find(r => r.start != null && r.start <= opts.tick && opts.tick <= r.end);
      if (hit) rn = hit.n;
    }
    await openRound(rn, false);
    if (opts.tick != null && S.rd) seekTo(Math.max(S.rd.freeze_end ?? S.rd.start, opts.tick));
    if (opts.follow && S.rd) {
      // follow: true → tú; o el SteamID de otro jugador (p. ej. un sospechoso desde la tarjeta Jugadores)
      const who = typeof opts.follow === "string" ? S.rd.players.find(p => p.id === opts.follow) : S.rd.players.find(p => p.me);
      if (who && S.follow !== who.id) followPlayer(who.id);
    }
    if (opts.play) play();
    loadList().catch(() => { });
  }

  function loadImages(m) {
    S.imgs = {};
    m.layers.forEach(l => { const im = new Image(); im.src = `/api/radar/${m.map}${l ? "?layer=" + l : ""}`; S.imgs[l] = im; });
    if (window.Callouts) Callouts.get(m.map).then(() => { if (S.meta === m && S.rd) { draw(); updatePanels(true); } });
  }

  async function getRound(n) {
    if (!S.cache.has(n)) S.cache.set(n, api(`/api/replay/${S.mid}/round/${n}`).then(prep));
    return S.cache.get(n);
  }

  async function openRound(n, keepPlaying = S.playing) {
    if (!S.meta || n < 1 || n > S.meta.rounds.length) return;
    const was = keepPlaying;
    pause();
    S.n = n;
    renderRounds();
    S.rd = await getRound(n);
    if (S.n !== n) return;
    S.tick = S.rd.start;
    S.marks = S.notes.filter(x => x.round === n); S.undo = []; S.drawing = null; closeNoteEditor();
    buildTimeline();
    renderMarkList();
    updatePanels(true);
    draw();
    if (n < S.meta.rounds.length) getRound(n + 1);   // precarga la siguiente
    if (was) play();
  }

  // Precalcula lo que el dibujo necesita consultar a menudo
  function prep(rd, meta = S.meta) {
    const pl = rd.players, byId = {};
    pl.forEach(p => { byId[p.id] = p; p.death = null; p.kills = 0; });
    rd.kills.forEach(k => { if (byId[k.v] && (byId[k.v].death == null || k.t < byId[k.v].death)) byId[k.v].death = k.t; if (byId[k.a] && !k.tk) byId[k.a].kills++; });
    rd.byId = byId;
    rd.len = pl.length ? pl[0].x.length : 0;
    rd.c4 = meta.weapons.indexOf("c4");
    rd.bomb.sort((a, b) => a.t - b.t);
    rd.plant = rd.bomb.find(b => b.k === "plant") || null;
    rd.kills.sort((a, b) => a.t - b.t);
    return rd;
  }

  // ---------------------------------------------------------- estado en un instante
  function idxAt(rd, tick) { const f = (tick - rd.start) / rd.step; return Math.max(0, Math.min(rd.len - 1, f)); }
  function pState(rd, p, tick) {
    const f = idxAt(rd, tick), i0 = Math.floor(f), i1 = Math.min(rd.len - 1, i0 + 1), a = f - i0;
    if (p.x[i0] == null) return null;
    const ok1 = p.x[i1] != null && (p.f[i1] & 1) === (p.f[i0] & 1);
    const i = a < 0.5 ? i0 : i1;
    return {
      x: ok1 ? lerp(p.x[i0], p.x[i1], a) : p.x[i0], y: ok1 ? lerp(p.y[i0], p.y[i1], a) : p.y[i0],
      yaw: ok1 ? lerpAng(p.r[i0], p.r[i1], a) : p.r[i0], hp: p.h[i], armor: p.a[i], w: p.w[i], f: p.f[i], money: p.m[i],
      alive: !!(p.f[i] & 1) && (p.death == null || tick < p.death), lower: !!(p.f[i] & 16),
    };
  }
  function invAt(p, tick) { let cur = null; for (const e of p.inv) { if (e[0] <= tick) cur = e[1]; else break; } return cur || []; }
  function bombAt(rd, tick) {
    let st = null;
    for (const b of rd.bomb) {
      if (b.t > tick) break;
      if (b.k === "pickup") st = { k: "carried", p: b.p };
      else if (b.k === "drop") { const p = rd.byId[b.p], s = p && pState(rd, p, b.t); st = s ? { k: "dropped", x: s.x, y: s.y, lower: s.lower } : null; }
      else if (b.k === "plant") { const p = rd.byId[b.p], s = p && pState(rd, p, b.t); st = { k: "planted", t: b.t, x: s ? s.x : 512, y: s ? s.y : 512, lower: s ? s.lower : false }; }
      else if (b.k === "defuse") st = { ...(st || {}), k: "defused", t2: b.t };
      else if (b.k === "explode") st = { ...(st || {}), k: "exploded", t2: b.t };
    }
    if (!st) { // antes de recogerla: la lleva quien la tenga en el inventario
      const c = rd.players.find(p => invAt(p, tick).includes(rd.c4));
      if (c) st = { k: "carried", p: c.id };
    }
    return st;
  }

  // ---------------------------------------------------------- dibujo
  // Dibuja el mapa en cualquier lienzo de 1024×1024. V lleva el estado: la Replay usa S y el creador de clips el suyo
  // (rd, tick, cam, follow, layer, autoLayer, imgs, meta, opts y, opcional, now para los parpadeos).
  function drawScene(g, V) {
    const rd = V.rd, t = V.tick, k = 1 / Math.pow(Math.max(1, V.cam.z), 0.65), scale = V.meta.scale || 5;
    const u = v => v / scale;                                   // unidades del juego -> píxeles del radar
    // Seguir a un jugador: la cámara se acerca suavemente
    if (V.follow && rd.byId[V.follow]) {
      const s = pState(rd, rd.byId[V.follow], t);
      if (s) { V.cam.x += (s.x - V.cam.x) * 0.18; V.cam.y += (s.y - V.cam.y) * 0.18; if (V.autoLayer && V.meta.layers.length > 1) V.layer = s.lower ? "lower" : ""; }
    }
    clampCam(V.cam);
    const z = V.cam.z;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = "#0b0712"; g.fillRect(0, 0, 1024, 1024);
    g.setTransform(z, 0, 0, z, 512 - V.cam.x * z, 512 - V.cam.y * z);
    const img = V.imgs[V.layer];
    if (img && img.complete && img.naturalWidth) g.drawImage(img, 0, 0, 1024, 1024);
    g.fillStyle = "rgba(11,7,18,.38)"; g.fillRect(0, 0, 1024, 1024);
    // Callouts: contorno y nombre de cada zona (pit, larga, corta…) del piso que se ve
    if (V.opts.zones && window.Callouts) Callouts.draw(g, V.meta.map, V.layer, k, z);
    const onLayer = lower => V.meta.layers.length < 2 || (lower ? "lower" : "") === V.layer;

    // Efectos de granada
    for (const fx of rd.effects) {
      if (t < fx.t || t > fx.end) continue;
      const age = (t - fx.t) / TR, left = (fx.end - t) / TR, a = (onLayer(fx.l) ? 1 : 0.3);
      g.save(); g.globalAlpha = a;
      if (fx.k === "smoke") {
        const r = u(144) * Math.min(1, 0.35 + age * 1.3), fade = Math.min(1, left / 2);
        const thrower = rd.byId[fx.p], ring = thrower ? COL[thrower.side] : "#ccc";
        const gr = g.createRadialGradient(fx.x, fx.y, r * 0.2, fx.x, fx.y, r);
        gr.addColorStop(0, `rgba(205,212,224,${0.92 * fade})`); gr.addColorStop(1, `rgba(170,178,190,${0.55 * fade})`);
        g.fillStyle = gr; g.beginPath(); g.arc(fx.x, fx.y, r, 0, 7); g.fill();
        g.strokeStyle = ring; g.globalAlpha = a * 0.6 * fade; g.lineWidth = 2 * k; g.stroke();
        if (fx.end - fx.t > 2 * TR) { g.globalAlpha = a * fade; g.fillStyle = "#333"; g.font = `${11 * k}px system-ui`; g.textAlign = "center"; g.fillText(Math.ceil(left) + "s", fx.x, fx.y + 4 * k); }
      } else if (fx.k === "molotov") {
        const r = u(150) * Math.min(1, 0.4 + age * 1.5), fl = 0.75 + 0.25 * Math.sin((V.now ?? performance.now()) / 90 + fx.x);
        const gr = g.createRadialGradient(fx.x, fx.y, 0, fx.x, fx.y, r);
        gr.addColorStop(0, `rgba(255,190,60,${0.85 * fl})`); gr.addColorStop(0.7, `rgba(255,100,20,${0.6 * fl})`); gr.addColorStop(1, "rgba(200,40,0,0)");
        g.fillStyle = gr; g.beginPath(); g.arc(fx.x, fx.y, r, 0, 7); g.fill();
      } else if (fx.k === "flash") {
        const p = age / 0.5, r = u(60) + p * u(260);
        g.fillStyle = `rgba(255,255,255,${0.85 * (1 - p)})`; g.beginPath(); g.arc(fx.x, fx.y, r, 0, 7); g.fill();
      } else if (fx.k === "he") {
        const p = age / 1, r = u(40) + p * u(320);
        g.strokeStyle = `rgba(255,93,77,${1 - p})`; g.lineWidth = 4 * k; g.beginPath(); g.arc(fx.x, fx.y, r, 0, 7); g.stroke();
        g.fillStyle = `rgba(255,140,60,${0.45 * (1 - p)})`; g.fill();
      } else if (fx.k === "decoy") {
        const p = (age % 1); g.strokeStyle = `rgba(154,163,173,${1 - p})`; g.lineWidth = 2 * k; g.beginPath(); g.arc(fx.x, fx.y, u(30) + p * u(80), 0, 7); g.stroke();
      }
      g.restore();
    }

    // Granadas en vuelo con su estela
    if (V.opts.nades) for (const n of rd.nades) {
      if (t < n.t0 || t > n.t1 + 4) continue;
      const col = NADE_COL[n.k] || "#fff", pts = n.path;
      let j = 0; while (j < pts.length - 1 && pts[j + 1][0] <= t) j++;
      const a = pts[j], b = pts[Math.min(j + 1, pts.length - 1)], f = b[0] > a[0] ? Math.min(1, (t - a[0]) / (b[0] - a[0])) : 0;
      const hx = lerp(a[1], b[1], f), hy = lerp(a[2], b[2], f);
      g.strokeStyle = col; g.globalAlpha = 0.55; g.lineWidth = 1.6 * k; g.setLineDash([4 * k, 3 * k]);
      g.beginPath(); g.moveTo(pts[0][1], pts[0][2]); for (let i = 1; i <= j; i++) g.lineTo(pts[i][1], pts[i][2]); g.lineTo(hx, hy); g.stroke();
      g.setLineDash([]); g.globalAlpha = 1; g.fillStyle = col; g.beginPath(); g.arc(hx, hy, 4 * k, 0, 7); g.fill();
      g.strokeStyle = "#000"; g.lineWidth = 1 * k; g.stroke();
    }

    // Marcas de muerte
    if (V.opts.deaths) for (const kl of rd.kills) {
      if (kl.t > t) break;
      const v = rd.byId[kl.v]; if (!v) continue;
      const s = pState(rd, v, kl.t - 1); if (!s) continue;
      g.globalAlpha = onLayer(s.lower) ? 0.85 : 0.25;
      cross(g, s.x, s.y, 6 * k, COL[v.side] || "#aaa", 2.4 * k);
      g.globalAlpha = 1;
    }
    // Líneas de kill recientes (1,2 s)
    for (const kl of rd.kills) {
      if (kl.t > t) break;
      const age = (t - kl.t) / TR; if (age > 1.2) continue;
      const A = rd.byId[kl.a], V = rd.byId[kl.v]; if (!A || !V || kl.a === kl.v) continue;
      const sa = pState(rd, A, kl.t), sv = pState(rd, V, kl.t - 1); if (!sa || !sv) continue;
      g.strokeStyle = COL[A.side]; g.globalAlpha = 1 - age / 1.2; g.lineWidth = 2 * k;
      g.beginPath(); g.moveTo(sa.x, sa.y); g.lineTo(sv.x, sv.y); g.stroke(); g.globalAlpha = 1;
    }

    // Bomba
    const bomb = bombAt(rd, t);
    if (bomb && (bomb.k === "dropped" || bomb.k === "planted" || bomb.k === "defused" || bomb.k === "exploded") && bomb.x != null) {
      g.globalAlpha = onLayer(bomb.lower) ? 1 : 0.35;
      if (bomb.k === "planted") {
        const left = BOMB_TIME - (t - bomb.t) / TR, blink = Math.sin((V.now ?? performance.now()) / (left < 10 ? 60 : 160)) > 0;
        g.strokeStyle = "rgba(255,60,60,.8)"; g.lineWidth = 2.5 * k;
        g.beginPath(); g.arc(bomb.x, bomb.y, 14 * k, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(0, left) / BOMB_TIME); g.stroke();
        bombIcon(g, bomb.x, bomb.y, 7 * k, blink ? "#ff3b3b" : "#7a1010");
      } else if (bomb.k === "exploded") {
        const age = (t - bomb.t2) / TR;
        if (age < 2) { g.fillStyle = `rgba(255,120,40,${0.7 * (1 - age / 2)})`; g.beginPath(); g.arc(bomb.x, bomb.y, u(200 + age * 500), 0, 7); g.fill(); }
      } else bombIcon(g, bomb.x, bomb.y, 6 * k, bomb.k === "defused" ? "#33c46b" : "#ff3b3b");
      g.globalAlpha = 1;
    }

    // Trazadores de disparo (120 ms)
    if (V.opts.tracers) for (const sh of rd.shots) {
      if (sh.t > t) break;
      const age = (t - sh.t) / TR; if (age > 0.12) continue;
      const p = rd.byId[sh.p], s = p && pState(rd, p, sh.t); if (!s) continue;
      const a = s.yaw * Math.PI / 180, L = u(900);
      g.strokeStyle = `rgba(255,236,140,${0.9 * (1 - age / 0.12)})`; g.lineWidth = 1.4 * k;
      g.beginPath(); g.moveTo(s.x, s.y); g.lineTo(s.x + Math.cos(a) * L, s.y - Math.sin(a) * L); g.stroke();
    }

    // Jugadores
    const flashed = {};
    for (const b of rd.blinds) if (b.t <= t && t < b.t + b.d * TR) flashed[b.v] = 1 - (t - b.t) / (b.d * TR);
    const carrier = bomb && bomb.k === "carried" ? bomb.p : null;
    for (const p of rd.players) {
      const s = pState(rd, p, t); if (!s || !s.alive) continue;
      const col = COL[p.side] || "#ccc", a = s.yaw * Math.PI / 180, R = 8.5 * k;
      g.globalAlpha = onLayer(s.lower) ? 1 : 0.3;
      if (V.opts.cones) {
        const L = 46 * k;
        const gr = g.createRadialGradient(s.x, s.y, R, s.x, s.y, L);
        gr.addColorStop(0, hexA(col, .42)); gr.addColorStop(1, hexA(col, 0));
        g.fillStyle = gr; g.beginPath(); g.moveTo(s.x, s.y); g.arc(s.x, s.y, L, -a - 0.55, -a + 0.55); g.closePath(); g.fill();
      }
      if (flashed[p.id]) { g.fillStyle = `rgba(255,255,255,${0.75 * flashed[p.id]})`; g.beginPath(); g.arc(s.x, s.y, R * 2, 0, 7); g.fill(); }
      g.fillStyle = col; g.beginPath(); g.arc(s.x, s.y, R, 0, 7); g.fill();
      g.strokeStyle = "rgba(0,0,0,.75)"; g.lineWidth = 1.5 * k; g.stroke();
      // vida como arco
      g.strokeStyle = s.hp > 60 ? "#3ddc84" : s.hp > 25 ? "#f5c542" : "#ff4d4d"; g.lineWidth = 2.2 * k;
      g.beginPath(); g.arc(s.x, s.y, R + 2.6 * k, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * s.hp / 100); g.stroke();
      // flecha de la mirada
      g.fillStyle = "#fff"; g.beginPath(); g.arc(s.x + Math.cos(a) * R * 0.55, s.y - Math.sin(a) * R * 0.55, 2.1 * k, 0, 7); g.fill();
      if (p.me) { g.strokeStyle = meCol("--neon-rgb", "#c77dff"); g.lineWidth = 2.4 * k; g.shadowColor = meCol("--acc-rgb", "#b45cff"); g.shadowBlur = 10; g.beginPath(); g.arc(s.x, s.y, R + 6 * k, 0, 7); g.stroke(); g.shadowBlur = 0; }
      if (V.follow === p.id) { g.strokeStyle = "#fff"; g.setLineDash([3 * k, 3 * k]); g.lineWidth = 1.5 * k; g.beginPath(); g.arc(s.x, s.y, R + 9 * k, 0, 7); g.stroke(); g.setLineDash([]); }
      if (carrier === p.id) bombIcon(g, s.x + R, s.y + R, 3.6 * k, "#ff3b3b");
      if (s.f & 8) { g.fillStyle = "#5aa2ff"; g.font = `bold ${10 * k}px system-ui`; g.textAlign = "center"; g.fillText("DESACTIVANDO", s.x, s.y + R + 14 * k); }
      if (V.opts.names) {
        g.font = `600 ${11 * k}px system-ui`; g.textAlign = "center"; g.lineWidth = 3 * k; g.strokeStyle = "rgba(0,0,0,.85)";
        const nm = (!p.me && window.Streamer ? Streamer.alias(p.name || "?") : (p.name || "?")).slice(0, 14);
        g.strokeText(nm, s.x, s.y - R - 6 * k); g.fillStyle = p.me ? "#e2c2ff" : "#fff"; g.fillText(nm, s.x, s.y - R - 6 * k);
      }
      g.globalAlpha = 1;
    }

    // Pizarra: dibujos y notas de la ronda (y el trazo que se está haciendo)
    if (V.opts.marks !== false && V.marks && V.marks.length) drawMarks(g, V, k, V.marks);
    if (V.drawing) drawMarks(g, V, k, [V.drawing]);
  }

  function drawMarks(g, V, k, list) {
    const t = V.tick, multi = V.meta.layers.length > 1;
    g.save(); g.lineCap = "round"; g.lineJoin = "round";
    for (const m of list) {
      const d = m.data, c = d.c || "#c77dff";
      g.globalAlpha = multi && (d.l || "") !== V.layer ? 0.28 : 1;
      g.strokeStyle = c; g.fillStyle = c; g.lineWidth = 3.4 * k; g.shadowColor = c; g.shadowBlur = 8 * k;
      if (m.kind === "pen" && d.pts.length > 1) {
        g.beginPath(); g.moveTo(d.pts[0][0], d.pts[0][1]); for (const p of d.pts) g.lineTo(p[0], p[1]); g.stroke();
      } else if (m.kind === "arrow") {
        const [ax, ay] = d.a, [bx, by] = d.b, an = Math.atan2(by - ay, bx - ax), h = Math.min(18 * k, Math.hypot(bx - ax, by - ay) * 0.5);
        g.beginPath(); g.moveTo(ax, ay); g.lineTo(bx - Math.cos(an) * h * 0.6, by - Math.sin(an) * h * 0.6); g.stroke();
        g.beginPath(); g.moveTo(bx, by); g.lineTo(bx - h * Math.cos(an - 0.45), by - h * Math.sin(an - 0.45)); g.lineTo(bx - h * Math.cos(an + 0.45), by - h * Math.sin(an + 0.45)); g.closePath(); g.fill();
      } else if (m.kind === "circle" && d.r > 0) {
        g.beginPath(); g.arc(d.x, d.y, d.r, 0, 7); g.stroke();
        g.shadowBlur = 0; g.globalAlpha *= 0.13; g.fill();
      } else if (m.kind === "note") {
        g.shadowBlur = 0;
        const dt = m.tick == null ? 0 : (t - m.tick) / TR, on = dt >= -NOTE_BEFORE && dt <= NOTE_AFTER;
        if (!on) {   // fuera de su momento: solo un punto, para saber que ahí hay una nota
          g.globalAlpha *= 0.55; g.beginPath(); g.arc(d.x, d.y, 4.5 * k, 0, 7); g.fill();
          g.strokeStyle = "#0b0712"; g.lineWidth = 1.5 * k; g.stroke(); continue;
        }
        const fade = Math.min(1, (NOTE_AFTER - dt) / 0.8, (dt + NOTE_BEFORE) / 0.4);
        g.globalAlpha *= Math.max(0, fade);
        const fs = 19 * k, pad = 9 * k, maxW = 320 * k;
        g.font = `600 ${fs}px "Segoe UI", system-ui, sans-serif`;
        const lines = wrapText(g, d.text, maxW), w = Math.max(...lines.map(l => g.measureText(l).width)) + pad * 2, hgt = lines.length * fs * 1.3 + pad * 1.6;
        const x = Math.max(4, Math.min(1020 - w, d.x - w / 2)), y = d.y - hgt - 10 * k;
        g.beginPath(); g.arc(d.x, d.y, 4.5 * k, 0, 7); g.fill();
        g.beginPath(); g.moveTo(d.x, d.y - 4 * k); g.lineTo(d.x, y + hgt); g.lineWidth = 2 * k; g.stroke();
        g.fillStyle = "rgba(11,7,18,.9)"; rrect(g, x, y, w, hgt, 6 * k); g.fill(); g.lineWidth = 1.8 * k; g.stroke();
        g.fillStyle = "#fff"; g.textAlign = "left"; g.textBaseline = "top";
        lines.forEach((l, i) => g.fillText(l, x + pad, y + pad * 0.8 + i * fs * 1.3));
        g.textBaseline = "alphabetic";
      }
    }
    g.restore();
  }
  function wrapText(g, text, maxW) {
    const out = []; let cur = "";
    for (const w of String(text).split(/\s+/)) {
      const t = cur ? cur + " " + w : w;
      if (g.measureText(t).width > maxW && cur) { out.push(cur); cur = w; } else cur = t;
    }
    if (cur) out.push(cur);
    return out.slice(0, 5);
  }
  function rrect(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }

  function draw() {
    const c = cv(); if (!c || !S.rd) return;
    const rd = S.rd, t = S.tick;
    drawScene(c.getContext("2d"), S);
    const bomb = bombAt(rd, t);
    // HUD (reloj, bomba, marcador, final de ronda)
    hud(rd, t, bomb);
    const now = performance.now();
    if (now - S.lastPanel > 120) { S.lastPanel = now; updatePanels(false); }
    moveHead();
  }

  function cross(g, x, y, r, col, w) { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); g.moveTo(x - r, y - r); g.lineTo(x + r, y + r); g.moveTo(x + r, y - r); g.lineTo(x - r, y + r); g.stroke(); }
  function bombIcon(g, x, y, r, col) { g.fillStyle = col; g.strokeStyle = "#000"; g.lineWidth = r * 0.3; g.beginPath(); g.rect(x - r, y - r * 0.7, r * 2, r * 1.4); g.fill(); g.stroke(); }
  function hexA(hex, a) { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; }

  function hud(rd, t, bomb) {
    const sb = rd.score_before;
    const mySide = (rd.players.find(p => p.me) || {}).side;
    const score = `<b class="ct">CT ${sb.CT}</b> : <b class="t">${sb.T} T</b> · Ronda ${rd.n}${mySide ? ` · tú eres <span class="${mySide === "T" ? "t" : "ct"}">${mySide}</span>` : ""}`;
    if (S.lastScore !== score) { $("#rpScore").innerHTML = score; S.lastScore = score; }
    // Probabilidad de victoria de tu equipo (o del CT si no jugaste) en este momento
    const wpEl = $("#rpWp"), wp = S.opts.wp && rd.wp && rd.wp.length ? rd.wp : null;
    if (wpEl.hidden !== !wp) wpEl.hidden = !wp;
    if (wp) {
      let p = wp[0][1]; for (const x of wp) { if (x[0] > t) break; p = x[1]; }
      const mine = mySide === "T" ? 100 - p : p, v = Math.round(mine);
      const html = `<small>${I18N.t(mySide ? "Victoria" : "Victoria CT")}</small><b class="${v >= 60 ? "up" : v <= 40 ? "down" : ""}">${v}%</b>`;
      if (S.lastWp !== html) { wpEl.innerHTML = html; S.lastWp = html; }
    }
    const clock = $("#rpClock");
    let ct, cls = "rp-clock";
    if (t < rd.freeze_end) { ct = "Compra " + fmtT((rd.freeze_end - t) / TR); cls += " buy"; }
    else if (bomb && bomb.k === "planted" && t < (bomb.t2 || Infinity)) ct = "—";
    else ct = fmtT(ROUND_TIME - (Math.min(t, rd.end_tick) - rd.freeze_end) / TR);
    setText(clock, ct); if (clock.className !== cls) clock.className = cls;
    // El temporizador de la bomba ocupa siempre su hueco (solo se hace visible): el HUD no se mueve
    const bt = $("#rpBomb");
    const left = bomb && bomb.k === "planted" ? BOMB_TIME - (t - bomb.t) / TR : -1;
    bt.style.visibility = left >= 0 ? "visible" : "hidden";
    setText(bt, "💣 " + Math.max(0, left).toFixed(1) + " s");
    const end = $("#rpEnd");
    // Solo se toca el cartel cuando cambia: poner «hidden» en cada fotograma (aunque ya lo estuviera) avisaba
    // 60 veces por segundo a la pastilla de los selectores, que nunca llegaba a moverse (la de la velocidad se
    // quedaba en 1×), y la obligaba a recalcular la página en cada fotograma
    if (t >= rd.end_tick) {
      const cls = `rp-endbanner ${rd.winner === "T" ? "t" : "ct"}`, html = `Gana ${rd.winner} · ${REASON[rd.reason] || esc(rd.reason || "")}`;
      if (end.hidden) end.hidden = false;
      if (end.className !== cls) end.className = cls;
      if (end._h !== html) { end.innerHTML = html; end._h = html; }
    } else if (!end.hidden) end.hidden = true;
    setText($("#rpTime"), `${fmtT((t - rd.start) / TR)} / ${fmtT((rd.end - rd.start) / TR)}`);
  }

  // ---------------------------------------------------------- paneles y killfeed
  // Los paneles se montan una vez por ronda con huecos fijos; después solo cambian los valores,
  // así nada se desplaza mientras se reproduce.
  const SECONDARY = ["knife", "c4", "taser", "flashbang", "smokegrenade", "hegrenade", "molotov", "incgrenade", "decoy",
    "glock", "usp_silencer", "hkp2000", "p250", "fiveseven", "tec9", "cz75a", "deagle", "revolver", "elite"];
  const UTIL_ORDER = ["flashbang", "smokegrenade", "hegrenade", "molotov", "incgrenade", "decoy"];
  const slot = cls => `<span class="wi ${cls}" role="img"></span>`;
  function setIcon(el, key) {
    if (!el) return;
    if (el._k === key) return;  // sin cambios: no tocar el DOM
    el._k = key;
    if (key) {
      el.style.setProperty("--icon", `url('/api/weapon-icon/${encodeURIComponent(key)}')`);
      el.style.visibility = "visible";
      const n = weaponName(key); el.title = n; el.setAttribute("aria-label", n);
    } else { el.style.visibility = "hidden"; el.removeAttribute("title"); el.removeAttribute("aria-label"); }
  }
  function setText(el, v) { v = String(v); if (el.textContent !== v) el.textContent = v; }
  // Paneles de equipo hasta 3/4 de la altura del mapa
  function syncTeamHeight() {
    const wrap = document.querySelector(".rp-mapwrap"), h = wrap ? wrap.getBoundingClientRect().height : 0;
    if (h > 0) $("#rpStage").style.setProperty("--rp-team-h", Math.round(h * 0.75) + "px");
  }
  function buildPanels() {
    syncTeamHeight();
    const rd = S.rd, mySide = (rd.players.find(p => p.me) || {}).side || "CT";
    const sides = [mySide, mySide === "T" ? "CT" : "T"];
    [["#rpTeamA", sides[0]], ["#rpTeamB", sides[1]]].forEach(([sel, side]) => {
      const ps = rd.players.filter(p => p.side === side);
      $(sel).innerHTML = `<div class="rp-team-h ${side === "T" ? "t" : "ct"}"><b>${side === "T" ? "Terroristas" : "Antiterroristas"}${side === mySide ? " · tu equipo" : ""}</b></div>` +
        ps.map(p => `<div class="rp-p${p.me ? " me" : ""}" data-id="${p.id}" title="Clic para seguir a ${esc(p.name)}">
            <div class="rp-p1"><span class="rp-name"><span class="rp-nm">${esc(p.name || "?")}</span><span class="rp-zone" translate="no"></span></span><span class="rp-k"></span><span class="rp-money"></span></div>
            <div class="rp-bars">
              <div class="rp-stat hp" title="Vida"><span class="num"></span><div class="track"><i></i></div></div>
              <div class="rp-stat ar"><span class="num"></span><div class="track"><i></i></div></div>
            </div>
            <div class="rp-p2">${slot("s-act")}${slot("s-prim")}<span class="rp-util">${slot("u0")}${slot("u1")}${slot("u2")}${slot("u3")}</span>
              <span class="rp-eq">${slot("e-arm")}${slot("e-kit")}${slot("e-c4")}</span></div>
          </div>`).join("");
      $(sel).querySelectorAll(".rp-p").forEach(row => { row._p = rd.byId[row.dataset.id]; });
    });
    $("#rpTeamA").onclick = $("#rpTeamB").onclick = e => { const r = e.target.closest(".rp-p"); if (r) followPlayer(r.dataset.id); };
    S.panelsFor = rd;
  }
  function updatePanels(force) {
    const rd = S.rd; if (!rd) return;
    if (force || S.panelsFor !== rd) buildPanels();
    const t = S.tick, W = S.meta.weapons;
    const bomb = bombAt(rd, t), carrier = bomb && bomb.k === "carried" ? bomb.p : null;
    document.querySelectorAll("#rpStage .rp-p").forEach(row => {
      const p = row._p; if (!p) return;
      const s = pState(rd, p, t) || { hp: 0, armor: 0, f: 0, w: -1, money: 0, alive: false };
      const inv = invAt(p, t).map(i => W[i]).filter(Boolean);
      const act = s.alive ? W[s.w] : null;
      const prim = inv.find(w => !SECONDARY.includes(w));
      const util = UTIL_ORDER.flatMap(u => inv.filter(w => w === u));
      const kc = countKills(rd, p.id, t);
      row.classList.toggle("dead", !s.alive);
      row.classList.toggle("fol", S.follow === p.id);
      // Zona en la que está (los callouts del mapa)
      const zEl = row.querySelector(".rp-zone"), zName = s.alive && window.Callouts ? Callouts.nameAt(S.meta.map, s.x, s.y, s.lower ? "lower" : "") : "";
      if (zEl.textContent !== zName) { zEl.textContent = zName; zEl.title = zName; }
      setText(row.querySelector(".rp-k"), kc ? kc + "K" : "");
      row.querySelector(".rp-k").classList.toggle("on", !!kc);
      setText(row.querySelector(".rp-money"), "$" + String(s.money).replace(/\B(?=(\d{3})+(?!\d))/g, window.NUMLOC === "en-US" ? "," : "."));
      const hp = row.querySelector(".hp"), ar = row.querySelector(".ar");
      setText(hp.querySelector(".num"), s.alive ? s.hp : "✝");
      const hi = hp.querySelector("i"); hi.style.width = (s.alive ? s.hp : 0) + "%"; hi.className = s.hp > 60 ? "hi" : s.hp > 25 ? "mid" : "lo";
      setText(ar.querySelector(".num"), s.alive ? s.armor : "");
      ar.querySelector("i").style.width = (s.alive ? Math.min(100, s.armor) : 0) + "%";
      ar.title = "Armadura" + (s.f & 2 ? " y casco" : "");
      setIcon(row.querySelector(".s-act"), act);
      setIcon(row.querySelector(".s-prim"), prim && prim !== act ? prim : null);
      for (let i = 0; i < 4; i++) setIcon(row.querySelector(".u" + i), util[i] || null);
      setIcon(row.querySelector(".e-arm"), s.alive && s.armor ? (s.f & 2 ? "armor_helmet" : "kevlar") : null);
      setIcon(row.querySelector(".e-kit"), s.alive && s.f & 4 ? "defuser" : null);
      setIcon(row.querySelector(".e-c4"), carrier === p.id ? "c4" : null);
    });
    // killfeed: las bajas de los últimos 6 s
    const feed = rd.kills.filter(k => k.t <= t && t - k.t < 6 * TR).slice(-5);
    const fkey = rd.n + ":" + feed.map(k => k.t + k.v).join(",");
    if (S.feedKey === fkey) return;  // el killfeed solo se redibuja cuando cambia
    S.feedKey = fkey;
    $("#rpFeed").innerHTML = feed.map(k => {
      const A = rd.byId[k.a], V = rd.byId[k.v];
      return `<div class="kf${(A && A.me) || (V && V.me) ? " mine" : ""}">${A && k.a !== k.v ? `<span class="${A.side === "T" ? "t" : "ct"}">${esc(A.name)}</span>` : ""}` +
        `${k.bl ? '<span class="kf-tag" title="Cegado">◎</span>' : ""}${wIcon(k.w) || esc(k.w || "")}${k.ns ? '<span class="kf-tag" title="Sin mira">NS</span>' : ""}${k.smk ? '<span class="kf-tag" title="A través del humo">☁</span>' : ""}` +
        `${k.wb ? '<span class="kf-tag" title="Atravesando pared">WB</span>' : ""}${k.hs ? '<span class="kf-tag hs" title="Headshot">HS</span>' : ""}` +
        `<span class="${V && V.side === "T" ? "t" : "ct"}">${esc(V ? V.name : "?")}</span></div>`;
    }).join("");
  }
  function countKills(rd, id, t) { return rd.kills.filter(k => k.a === id && !k.tk && k.t <= t).length || ""; }

  // ---------------------------------------------------------- línea de tiempo
  function buildTimeline() {
    const rd = S.rd, tl = $("#rpTimeline"), len = rd.end - rd.start;
    const pos = t => ((t - rd.start) / len * 100).toFixed(2) + "%";
    tl.querySelector(".rp-tl-freeze").style.width = pos(rd.freeze_end);
    tl.querySelector(".rp-tl-marks").innerHTML =
      rd.kills.map(k => {
        const A = rd.byId[k.a], V = rd.byId[k.v], mine = A && A.me, died = V && V.me;
        return `<i class="mk ${A ? (A.side === "T" ? "t" : "ct") : ""}${mine ? " mine" : ""}${died ? " died" : ""}" style="left:${pos(k.t)}" title="${esc(A ? A.name : "?")} ➜ ${esc(V ? V.name : "?")} (${fmtT((k.t - rd.start) / TR)})"></i>`;
      }).join("") +
      rd.bomb.filter(b => ["plant", "defuse", "explode"].includes(b.k)).map(b => `<i class="mk bomb ${b.k}" style="left:${pos(b.t)}" title="${{ plant: "Bomba plantada", defuse: "Bomba desactivada", explode: "Explosión" }[b.k]}"></i>`).join("") +
      S.marks.filter(x => x.kind === "note" && x.tick != null).map(x => `<i class="mk note" style="left:${pos(x.tick)};--c:${x.data.c}"></i>`).join("");
    tl.querySelector(".rp-tl-end")?.remove();
    tl.insertAdjacentHTML("beforeend", `<div class="rp-tl-end" style="left:${pos(rd.end_tick)}"></div>`);
    // Cinta de probabilidad de victoria de tu equipo: escalones en cada baja, plantado o desactivado
    tl.querySelector(".rp-tl-wp")?.remove();
    if (S.opts.wp && rd.wp && rd.wp.length) {
      const mySide = (rd.players.find(p => p.me) || {}).side;
      const X = t => ((t - rd.start) / len * 1000).toFixed(1), Y = p => (100 - (mySide === "T" ? 100 - p : p)).toFixed(1);
      let d = `M${X(rd.wp[0][0])} ${Y(rd.wp[0][1])}`;
      for (const [t, p] of rd.wp.slice(1)) d += `H${X(t)}V${Y(p)}`;
      d += `H${X(rd.end_tick)}`;
      const col = mySide === "T" ? "var(--t-side)" : "var(--ct-side)";
      tl.querySelector(".rp-tl-fill").insertAdjacentHTML("afterend", `<svg class="rp-tl-wp" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">
        <line x1="0" x2="1000" y1="50" y2="50" class="mid"/><path d="${d}V100H${X(rd.wp[0][0])}Z" style="fill:${col}" class="area"/>
        <path d="${d}" style="stroke:${col}" class="ln"/></svg>`);
    }
  }
  function moveHead() {
    const rd = S.rd; if (!rd) return;
    const p = ((S.tick - rd.start) / (rd.end - rd.start) * 100).toFixed(3) + "%";
    const tl = $("#rpTimeline"); tl.querySelector(".rp-tl-head").style.left = p; tl.querySelector(".rp-tl-fill").style.width = p;
  }
  function seekTo(t) { const rd = S.rd; if (!rd) return; S.tick = Math.max(rd.start, Math.min(rd.end, t)); draw(); updatePanels(false); }

  // ---------------------------------------------------------- reproducción
  function loop(now) {
    if (!S.visible) { S.raf = null; return; }
    // Tiempo real entre fotogramas. Antes se cortaba a 100 ms: si la ventana iba a menos de 10 fotogramas por
    // segundo (más fácil a 4× u 8×, con más disparos y granadas que pintar), se perdía tiempo y la repetición
    // iba más lenta que la velocidad elegida. Solo se descartan los saltos de más de 2,5 s (ventana minimizada
    // o pestaña en segundo plano: ahí no se pinta nada), para no adelantar de golpe al volver.
    const gap = S.lastT ? now - S.lastT : 0; S.lastT = now;
    const dt = gap > 2500 || document.hidden ? 0 : gap;
    if (S.playing && S.rd) {
      S.tick += dt / 1000 * TR * S.speed;
      if (S.tick >= S.rd.end) {
        S.tick = S.rd.end;
        if (S.opts.auto && S.n < S.meta.rounds.length) { openRound(S.n + 1, true); }
        else pause();
      }
    }
    draw();
    S.raf = requestAnimationFrame(loop);
  }
  function play() { if (!S.rd) return; if (S.tick >= S.rd.end) S.tick = S.rd.start; S.playing = true; $("#rpPlay").textContent = "⏸"; $("#rpPlay").setAttribute("aria-label", "Pausa"); }
  function pause() { S.playing = false; const b = $("#rpPlay"); if (b) { b.textContent = "▶"; b.setAttribute("aria-label", "Reproducir"); } }
  function toggle() { S.playing ? pause() : play(); }
  function setSpeed(v) { S.speed = v; $("#rpSpeed").querySelectorAll("button").forEach(b => b.classList.toggle("on", +b.dataset.s === v)); }

  // ---------------------------------------------------------- pizarra (dibujos y notas)
  const jfetch = (u, method, body) => fetch(u, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) })
    .then(r => r.json().then(j => { if (!r.ok) throw new Error(j.error || r.status); return j; }));
  async function loadMarks(mid) {
    try { S.notes = await api(`/api/replay/${mid}/notes`); } catch { S.notes = []; }
    if (S.mid !== mid) return;
    syncMarks();
  }
  // Tras cualquier cambio: ronda actual, rondas marcadas, línea de tiempo y lista
  function syncMarks() {
    S.marks = S.notes.filter(x => x.round === S.n);
    S.noteRounds = new Set(S.notes.map(x => x.round));
    if (S.meta) renderRounds();
    if (S.rd) { buildTimeline(); moveHead(); }
    renderMarkList(); draw();
  }
  async function saveMark(kind, data, tick) {
    try {
      const m = await jfetch(`/api/replay/${S.mid}/notes`, "POST", { round: S.n, kind, tick: Math.round(tick), data });
      S.notes.push(m); S.undo.push(m.id); syncMarks();
      return m;
    } catch (e) { toast("No se pudo guardar: " + e.message); draw(); }
  }
  async function delMark(id) {
    await jfetch(`/api/replay/notes/${id}`, "DELETE").catch(() => { });
    S.notes = S.notes.filter(x => x.id !== id); S.undo = S.undo.filter(x => x !== id); syncMarks();
  }
  async function undoMark() {
    const id = S.undo.pop() ?? [...S.marks].filter(x => x.kind !== "note").pop()?.id;
    if (id != null) delMark(id);
  }
  async function clearDrawings() {
    const n = S.marks.filter(x => x.kind !== "note").length; if (!n) return;
    if (!confirm(`¿Borrar los ${n} dibujos de la ronda ${S.n}? Las notas de texto se quedan.`)) return;
    await jfetch(`/api/replay/${S.mid}/notes?round=${S.n}&drawings=1`, "DELETE").catch(() => { });
    S.notes = S.notes.filter(x => !(x.round === S.n && x.kind !== "note")); S.undo = []; syncMarks();
  }
  function setTool(t) {
    S.tool = t; closeNoteEditor();
    const c = cv(); if (c) c.classList.toggle("drawing", t !== "move");
    renderDrawBar();
  }
  function renderDrawBar() {
    const el = $("#rpDraw"); if (!el) return;
    el.innerHTML = TOOLS.map(([k, ic, tt]) => `<button data-t="${k}" class="${S.tool === k ? "on" : ""}" title="${tt}" aria-label="${tt}" aria-pressed="${S.tool === k}">${ic}</button>`).join("") +
      `<span class="rp-draw-sep"></span>` +
      INK.map(([c, n]) => `<button data-c="${c}" class="ink${S.ink === c ? " on" : ""}" style="--c:${c}" title="Color: ${n}" aria-label="Color ${n}" aria-pressed="${S.ink === c}"></button>`).join("") +
      `<span class="rp-draw-sep"></span><button data-a="undo" title="Deshacer el último dibujo (Ctrl+Z)" aria-label="Deshacer">↶</button>`;
    el.onclick = e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.t) setTool(b.dataset.t);
      else if (b.dataset.c) { S.ink = b.dataset.c; if (S.tool === "move") S.tool = "pen"; setTool(S.tool); }
      else if (b.dataset.a === "undo") undoMark();
    };
  }
  function renderMarkList() {
    const el = $("#rpMarks"); if (!el) return;
    const notes = S.marks.filter(x => x.kind === "note").sort((a, b) => (a.tick ?? 0) - (b.tick ?? 0));
    const draws = S.marks.length - notes.length, rd = S.rd;
    const at = x => rd && x.tick != null ? fmtT((x.tick - (rd.freeze_end ?? rd.start)) / TR) : "";
    el.innerHTML = !S.marks.length
      ? `<span class="muted">Pizarra: dibuja sobre el mapa con ✏️ ➚ ◯ o deja una nota 📝 en el momento que quieras. Se guardan en esta ronda, se marcan en la línea de tiempo y salen en los clips 2D y en el Buscador de jugadas («Con nota»).</span>`
      : `<span class="rp-marks-h">Ronda ${S.n}</span>` + notes.map(x => `<span class="rp-mk" style="--c:${x.data.c}">
          <button class="rp-mk-go" data-go="${x.id}" title="Ir a este momento">📝 <b>${at(x)}</b> ${esc(x.data.text)}</button>
          <button class="rp-mk-b" data-ed="${x.id}" title="Editar la nota" aria-label="Editar">✎</button><button class="rp-mk-b" data-del="${x.id}" title="Borrar la nota" aria-label="Borrar">✕</button></span>`).join("") +
        (draws ? `<span class="rp-mk">✏️ ${draws} dibujo${draws > 1 ? "s" : ""}<button class="rp-mk-b" data-clear="1" title="Borrar los dibujos de esta ronda" aria-label="Borrar dibujos">✕</button></span>` : "");
    el.onclick = e => {
      const b = e.target.closest("button"); if (!b) return;
      const find = id => S.notes.find(x => x.id === +id);
      if (b.dataset.go) { const x = find(b.dataset.go); if (x) { pause(); seekTo(x.tick - 0.5 * TR); } }
      else if (b.dataset.ed) { const x = find(b.dataset.ed); if (x) { pause(); seekTo(x.tick - 0.5 * TR); openNoteEditor(x.data, x); } }
      else if (b.dataset.del) delMark(+b.dataset.del);
      else if (b.dataset.clear) clearDrawings();
    };
  }
  // Editor de notas: una caja sobre el mapa, en el punto donde se hizo clic
  function openNoteEditor(w, existing) {
    closeNoteEditor();
    const wrap = document.querySelector(".rp-mapwrap"), c = cv(), r = c.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
    const px = ((w.x - S.cam.x) * S.cam.z + 512) * r.width / 1024 + r.left - wr.left, py = ((w.y - S.cam.y) * S.cam.z + 512) * r.height / 1024 + r.top - wr.top;
    const f = document.createElement("form");
    f.className = "rp-note-ed"; f.id = "rpNoteEd";
    f.style.left = Math.max(6, Math.min(wr.width - 290, px - 140)) + "px"; f.style.top = Math.max(6, Math.min(wr.height - 60, py + 12)) + "px";
    f.innerHTML = `<input maxlength="160" placeholder="Nota en ${fmtT((S.tick - (S.rd.freeze_end ?? S.rd.start)) / TR)} (Intro para guardar)" aria-label="Texto de la nota" value="${existing ? esc(existing.data.text) : ""}">
      <button class="btn sm" type="submit">Guardar</button><button class="rp-mk-b" type="button" title="Cancelar (Esc)" aria-label="Cancelar">✕</button>`;
    wrap.appendChild(f);
    const inp = f.querySelector("input"); inp.focus(); inp.select();
    f.querySelector("button[type=button]").onclick = closeNoteEditor;
    inp.onkeydown = e => { if (e.key === "Escape") { e.stopPropagation(); closeNoteEditor(); } };
    f.onsubmit = async e => {
      e.preventDefault();
      const text = inp.value.trim(); if (!text) { closeNoteEditor(); return; }
      if (existing) {
        try {
          const m = await jfetch(`/api/replay/notes/${existing.id}`, "PATCH", { data: Object.assign({}, existing.data, { text }) });
          Object.assign(existing, m); syncMarks();
        } catch (err) { toast("No se pudo guardar: " + err.message); }
      } else await saveMark("note", { x: w.x, y: w.y, text, c: S.ink, l: S.layer }, S.tick);
      closeNoteEditor();
    };
  }
  function closeNoteEditor() { $("#rpNoteEd")?.remove(); }
  // Trazos con el ratón (en coordenadas del radar)
  function startMark(e) {
    if (!S.rd) return;
    pause();
    const w = toWorld(e);
    if (S.tool === "note") { openNoteEditor(w); return; }
    const base = { c: S.ink, l: S.layer };
    S.drawing = S.tool === "pen" ? { kind: "pen", data: { ...base, pts: [[w.x, w.y]] } }
      : S.tool === "arrow" ? { kind: "arrow", data: { ...base, a: [w.x, w.y], b: [w.x, w.y] } }
      : { kind: "circle", data: { ...base, x: w.x, y: w.y, r: 0 } };
    cv().setPointerCapture(e.pointerId);
  }
  function moveMark(e) {
    const d = S.drawing.data, w = toWorld(e);
    if (S.drawing.kind === "pen") { const l = d.pts[d.pts.length - 1]; if (Math.hypot(w.x - l[0], w.y - l[1]) * S.cam.z > 2.5) d.pts.push([w.x, w.y]); }
    else if (S.drawing.kind === "arrow") d.b = [w.x, w.y];
    else d.r = Math.hypot(w.x - d.x, w.y - d.y);
    draw();
  }
  function endMark() {
    const m = S.drawing; S.drawing = null; if (!m) return;
    const d = m.data, z = S.cam.z;
    const big = m.kind === "pen" ? d.pts.length > 2 : m.kind === "arrow" ? Math.hypot(d.b[0] - d.a[0], d.b[1] - d.a[1]) * z > 10 : d.r * z > 5;
    if (!big) { draw(); return; }
    if (m.kind === "pen") d.pts = d.pts.map(p => [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]);
    saveMark(m.kind, d, S.tick);
  }

  // ---------------------------------------------------------- cámara
  function clampCam(cam = S.cam) {
    const half = 512 / cam.z;
    cam.x = Math.max(half, Math.min(1024 - half, cam.x)); cam.y = Math.max(half, Math.min(1024 - half, cam.y));
    if (cam.z <= 1) { cam.x = cam.y = 512; }
  }
  function toWorld(e) {
    const r = cv().getBoundingClientRect(), sx = (e.clientX - r.left) * 1024 / r.width, sy = (e.clientY - r.top) * 1024 / r.height;
    return { sx, sy, x: (sx - 512) / S.cam.z + S.cam.x, y: (sy - 512) / S.cam.z + S.cam.y };
  }
  function zoomAt(f, w) {
    const z0 = S.cam.z, z1 = Math.max(1, Math.min(6, z0 * f));
    if (w) { S.cam.x = w.x - (w.x - S.cam.x) * z0 / z1; S.cam.y = w.y - (w.y - S.cam.y) * z0 / z1; }
    S.cam.z = z1; clampCam(); draw();
  }
  function followPlayer(id) {
    S.follow = S.follow === id ? null : id;
    if (S.follow && S.cam.z < 2) S.cam.z = 2.2;
    if (!S.follow) S.autoLayer = true;
    updatePanels(false); draw();
  }

  // ---------------------------------------------------------- UI
  function renderRounds() {
    const el = $("#rpRounds"); if (!S.meta) return;
    el.innerHTML = S.meta.rounds.map(r => {
      const won = r.my_side && r.winner === r.my_side;
      const tt = `Ronda ${r.n} · ${won ? "ganada" : "perdida"} · ${REASON[r.reason] || r.reason || ""} · ${r.my_kills} kills tuyas · eras ${r.my_side || "?"}`;
      // con notas: el título ya traducido + el aviso (el traductor no conoce la frase completa)
      const title = S.noteRounds.has(r.n) ? `${I18N.t(tt)} · ${I18N.lang === "en" ? "has drawings or notes" : "con dibujos o notas"}` : tt;
      return `<button class="hr ${won ? "W" : "L"}${r.n === S.n ? " on" : ""}${r.n === 13 ? " half" : ""}${S.noteRounds.has(r.n) ? " noted" : ""}" data-n="${r.n}" title="${esc(title)}">${r.n}${r.my_kills ? `<sup>${r.my_kills}</sup>` : ""}</button>`;
    }).join("");
    el.onclick = e => { const b = e.target.closest("button[data-n]"); if (b) openRound(+b.dataset.n); };
    const on = el.querySelector(".on");
    if (on) el.scrollLeft = on.offsetLeft - el.clientWidth / 2;
  }

  function initUI() {
    // Los paneles de equipo llegan hasta ~3/4 de la altura del mapa (siguen su tamaño)
    new ResizeObserver(syncTeamHeight).observe(document.querySelector(".rp-mapwrap"));
    addEventListener("resize", syncTeamHeight);
    $("#rpSpeed").innerHTML = SPEEDS.map(v => `<button data-s="${v}"${v === S.speed ? ' class="on"' : ""}>${v}×</button>`).join("");
    $("#rpSpeed").onclick = e => { const b = e.target.closest("button"); if (b) setSpeed(+b.dataset.s); };
    $("#rpToggles").innerHTML = TOGGLES.map(([k, l]) => `<label class="switch"><input type="checkbox" data-o="${k}"${S.opts[k] ? " checked" : ""}> ${l}</label>`).join("");
    $("#rpToggles").onchange = e => { const k = e.target.dataset.o; if (!k) return; S.opts[k] = e.target.checked; try { localStorage.setItem(OPT_KEY, JSON.stringify(S.opts)); } catch { } if (k === "wp" && S.rd) { buildTimeline(); S.lastWp = null; } draw(); updatePanels(true); };
    $("#rpPlay").onclick = toggle;
    $("#rpBack").onclick = () => seekTo(S.tick - 5 * TR);
    $("#rpFwd").onclick = () => seekTo(S.tick + 5 * TR);
    $("#rpPrev").onclick = () => openRound(S.n - 1);
    $("#rpNext").onclick = () => openRound(S.n + 1);
    $("#rpZoomIn").onclick = () => zoomAt(1.5);
    $("#rpZoomOut").onclick = () => zoomAt(1 / 1.5);
    $("#rpZoomReset").onclick = () => { S.cam = { x: 512, y: 512, z: 1 }; S.follow = null; draw(); };

    // Línea de tiempo: clic y arrastre
    const tl = $("#rpTimeline");
    const seekEv = e => { const r = tl.getBoundingClientRect(), f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)); seekTo(S.rd.start + f * (S.rd.end - S.rd.start)); };
    tl.addEventListener("pointerdown", e => { if (!S.rd) return; tl.setPointerCapture(e.pointerId); S.scrub = true; seekEv(e); });
    tl.addEventListener("pointermove", e => { if (S.scrub) seekEv(e); });
    tl.addEventListener("pointerup", () => { S.scrub = false; });

    // Mapa: rueda = zoom, arrastrar = mover, clic = seguir jugador, doble clic = ver todo
    const c = cv();
    c.addEventListener("wheel", e => { e.preventDefault(); zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, toWorld(e)); }, { passive: false });
    let drag = null;
    c.addEventListener("pointerdown", e => { if (S.tool !== "move") { if (e.button === 0) startMark(e); return; } c.setPointerCapture(e.pointerId); drag = { x: e.clientX, y: e.clientY, cx: S.cam.x, cy: S.cam.y, moved: false }; });
    c.addEventListener("pointermove", e => {
      if (S.drawing) { moveMark(e); return; }
      if (!drag) return;
      const r = c.getBoundingClientRect(), dx = (e.clientX - drag.x) * 1024 / r.width / S.cam.z, dy = (e.clientY - drag.y) * 1024 / r.height / S.cam.z;
      if (Math.abs(dx) + Math.abs(dy) > 2) { drag.moved = true; S.follow = null; }
      if (drag.moved) { S.cam.x = drag.cx - dx; S.cam.y = drag.cy - dy; clampCam(); draw(); }
    });
    c.addEventListener("pointerup", e => {
      if (S.drawing) { endMark(); return; }
      if (drag && !drag.moved && S.rd) {
        const w = toWorld(e); let best = null, bd = 1e9;
        for (const p of S.rd.players) {
          const s = pState(S.rd, p, S.tick); if (!s || !s.alive) continue;
          const d = Math.hypot((s.x - w.x) * S.cam.z, (s.y - w.y) * S.cam.z); if (d < bd) { bd = d; best = p; }
        }
        if (best && bd < 26) followPlayer(best.id); else if (S.follow) followPlayer(S.follow);
      }
      drag = null;
    });
    c.addEventListener("pointercancel", () => { S.drawing = null; drag = null; draw(); });
    renderDrawBar();
    c.addEventListener("dblclick", () => { if (S.tool !== "move") return; S.cam = { x: 512, y: 512, z: 1 }; S.follow = null; draw(); });

    // Teclado
    addEventListener("keydown", e => {
      if (!S.visible || !S.rd || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "") || document.querySelector("dialog[open]")) return;
      const k = e.key;
      if (k === " ") { e.preventDefault(); toggle(); }
      else if (k === "ArrowLeft") { e.preventDefault(); seekTo(S.tick - (e.shiftKey ? 1 : 5) * TR); }
      else if (k === "ArrowRight") { e.preventDefault(); seekTo(S.tick + (e.shiftKey ? 1 : 5) * TR); }
      else if (k === "ArrowUp") { e.preventDefault(); setSpeed(SPEEDS[Math.min(SPEEDS.length - 1, SPEEDS.indexOf(S.speed) + 1)]); }
      else if (k === "ArrowDown") { e.preventDefault(); setSpeed(SPEEDS[Math.max(0, SPEEDS.indexOf(S.speed) - 1)]); }
      else if ((e.ctrlKey || e.metaKey) && (k === "z" || k === "Z")) { e.preventDefault(); undoMark(); }
      else if (e.ctrlKey || e.metaKey || e.altKey) return;
      else if (k === "m" || k === "M") setTool("move");
      else if (k === "d" || k === "D") setTool("pen");
      else if (k === "f" || k === "F") setTool("arrow");
      else if (k === "c" || k === "C") setTool("circle");
      else if (k === "t" || k === "T") setTool("note");
      else if (k === "n" || k === "N") openRound(S.n + 1);
      else if (k === "p" || k === "P") openRound(S.n - 1);
      else if (k === "Escape" && S.tool !== "move") setTool("move");
      else if (k === "Escape") { S.follow = null; S.cam = { x: 512, y: 512, z: 1 }; draw(); }
    });
  }

  window.Replay = {
    visible(v) {
      S.visible = v;
      if (!v) { pause(); return; }
      if (!S.inited) { S.inited = true; initUI(); loadList().catch(() => msg("No se pudo cargar la lista de partidas.")); }
      S.lastT = 0;
      if (!S.raf) S.raf = requestAnimationFrame(loop);
    },
    open(id, round, opts) { location.hash = "#replay"; this.visible(true); openMatch(id, round, opts || {}); },
    // Motor de dibujo para el creador de clips (pestaña Clips): mismo aspecto que la Replay, en cualquier lienzo
    engine: { drawScene, pState, bombAt, prep, clampCam, TR, COL, REASON, ROUND_TIME, BOMB_TIME },
  };
  if (location.hash === "#replay") window.Replay.visible(true);
})();
