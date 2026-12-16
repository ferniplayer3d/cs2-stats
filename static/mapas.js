// =====================================================================
// Mapas (pestaña Mapas): cada mapa con sus callouts, cómo te va en cada zona y un modo para aprenderlos.
// Las zonas y sus nombres vienen de Callouts (callouts.js).
// =====================================================================
(() => {
  const MAP_NAME = m => (m || "").replace(/^de_|^cs_/, "").replace(/^./, c => c.toUpperCase()).replace("Dust2", "Dust II").replace("Cbble", "Cobblestone");
  const MODES = [["explore", "Explorar"], ["stats", "Tu rendimiento"], ["deaths", "Dónde te matan"], ["quiz", "Practicar"]];
  const DZ_TOP = 12;
  const SIDES = [["", "T y CT"], ["T", "T"], ["CT", "CT"]];
  const QTYPES = [["find", "Encuentra la zona"], ["name", "Di el nombre"]];
  const OPT_KEY = "cs2fp.mapas", REC_KEY = "cs2fp.calloutsQuiz", QN = 10, MIN_DUELS = 3;
  const RED = [255, 77, 94], GREEN = [61, 220, 132], GRAY = [139, 133, 152];
  const nf = v => Number(v).toLocaleString(window.NUMLOC || "es-ES");
  const EN = () => window.I18N && I18N.lang === "en", L = (es, en) => EN() ? en : es;   // frases con datos: enteras en cada idioma
  const veces = n => EN() ? `${n} ${n === 1 ? "time" : "times"}` : `${n} ${n === 1 ? "vez" : "veces"}`;
  const dec = (v, n = 2) => Number(v).toLocaleString(window.NUMLOC || "es-ES", { minimumFractionDigits: n, maximumFractionDigits: n });

  const saved = (() => { try { return JSON.parse(localStorage.getItem(OPT_KEY)) || {}; } catch { return {}; } })();
  const S = { list: null, map: saved.map || "de_dust2", mode: saved.mode || "explore", side: saved.side || "", qtype: saved.qtype || "find",
              layer: "", data: null, stats: null, statsFor: null, hover: null, sel: null, q: "", quiz: null, visible: false,
              lu: null, luFor: null, inited: false, dz: null, dzFor: null, dzSel: null, dzAll: false, dzShoot: !!saved.dzShoot };
  const save = () => { try { localStorage.setItem(OPT_KEY, JSON.stringify({ map: S.map, mode: S.mode, side: S.side, qtype: S.qtype, dzShoot: S.dzShoot })); } catch { } };
  const C = () => window.Callouts;
  const N = z => C().name(z), ALT = z => { const a = C().alt(z); return a && a !== C().name(z) ? a : ""; };
  const zonesHere = () => S.data ? S.data.zones.filter(z => z.lvl === S.layer) : [];
  const uniq = () => { const seen = new Set(); return S.data.zones.filter(z => !seen.has(z.id) && seen.add(z.id)); };

  function seg(el, opts, cur, cb) {
    el.innerHTML = opts.map(([v, t]) => `<button data-v="${v}"${v === cur ? ' class="on"' : ""}>${t}</button>`).join("");
    el.onclick = e => { const b = e.target.closest("button"); if (!b || b.disabled) return; el.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); cb(b.dataset.v); };
  }

  // ------------------------------------------------------------ datos
  async function loadList() {
    if (!S.list) {
      try { S.list = await api("/api/callouts"); } catch { S.list = { maps: [] }; }
    }
    const maps = S.list.maps || [];
    if (!maps.length) { $("#mpStage").innerHTML = `<div class="empty">No se encontraron los datos de los mapas.</div>`; return; }
    if (!maps.some(m => m.map === S.map)) S.map = maps[0].map;
    seg($("#mpMaps"), maps.map(m => [m.map, MAP_NAME(m.map)]), S.map, v => { S.map = v; save(); loadMap(); });
    seg($("#mpMode"), MODES, S.mode, v => { S.mode = v; save(); if (v !== "quiz") S.quiz = null; S.sel = null; render(); if (v === "stats") loadStats(); if (v === "deaths") loadDeaths(); });
    seg($("#mpLang"), [["es", "Español"], ["en", "Inglés"]], C().lang(), v => C().setLang(v));
    if (!S.data || S.data.map !== S.map) await loadMap();
    else { render(); loadStats(); }
  }

  async function loadMap() {
    S.sel = S.hover = null; S.quiz = null; S.layer = "";
    $("#mpRadar").classList.add("loading-soft");
    S.data = await C().get(S.map);
    $("#mpRadar").classList.remove("loading-soft");
    if (!S.data) { $("#mpSide").innerHTML = `<div class="empty">No hay zonas para este mapa.</div>`; return; }
    const ly = $("#mpLayer"), layers = S.data.radar_layers || [""];
    ly.hidden = layers.length < 2;
    seg(ly, layers.map(l => [l, l ? "Piso inferior" : "Piso superior"]), S.layer, v => { S.layer = v; S.hover = null; drawMap(); if (S.mode !== "quiz") drawSide(); });
    render();
    loadStats();
    if (S.mode === "deaths") loadDeaths();
  }

  // Dónde te matan (cs2stats/practica.py): tus muertes juntadas por sitio, con la línea para practicarlo
  async function loadDeaths(force) {
    if (S.dzFor === S.map && !force) return;
    const map = S.map;
    S.dzFor = map; S.dz = null; S.dzSel = null; S.dzAll = false;
    if (S.mode === "deaths") drawSide();
    try { S.dz = await api(`/api/practica/${map}`); } catch { S.dz = { spots: [], matches: 0, deaths: 0 }; }
    if (S.map !== map) return;
    if (S.mode === "deaths") render();
    const h = S.dz.heights || {};
    clearTimeout(S.dzT);
    if (h.running && S.visible) S.dzT = setTimeout(() => { if (S.mode === "deaths" && S.map === map) loadDeaths(true); }, 5000);
  }
  const dzSpots = () => ((S.dz && S.dz.spots) || []).map((s, i) => ({ ...s, i })).filter(s => !S.side || s.side === S.side);

  async function loadStats() {
    if (S.statsFor === S.map) return;
    const map = S.map;
    S.statsFor = map; S.stats = null;
    try { S.stats = await api(`/api/callouts/${map}/stats`); } catch { S.stats = { matches: 0, zones: {} }; }
    if (S.map === map && S.mode !== "quiz") render();
  }

  // Duelos de una zona según el lado elegido
  function duel(id) {
    const z = S.stats && S.stats.zones[id];
    if (!z) return { k: 0, d: 0, n: 0 };
    const k = S.side ? z["k" + S.side] : z.k, d = S.side ? z["d" + S.side] : z.d;
    return { k, d, n: k + d, kd: d ? k / d : null };
  }
  const kdTxt = s => s.d ? dec(s.k / s.d) : s.k ? "∞" : "–";
  // Divergente: rojo (pierdes duelos) · gris (igualado) · verde (ganas)
  function kdColor(s) {
    const t = Math.max(-1, Math.min(1, Math.log2((s.k + 0.5) / (s.d + 0.5)) / 1.4));
    const to = t < 0 ? RED : GREEN, a = Math.abs(t);
    return `rgb(${GRAY.map((c, i) => Math.round(c + (to[i] - c) * a)).join(" ")})`;
  }

  // ------------------------------------------------------------ dibujo
  function render() {
    $("#viewMapas").dataset.mode = S.mode;
    const ss = $("#mpSideSeg");
    ss.hidden = S.mode !== "stats" && S.mode !== "deaths";
    if (!ss.hidden) seg(ss, SIDES, S.side, v => { S.side = v; S.dzSel = null; save(); render(); });
    $("#mpLayer").querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.v === S.layer));
    drawMap(); drawSide(); drawLegend();
  }

  const pathOf = z => z.polys.map(h => "M" + h.map(p => p.join(",")).join("L") + "Z").join("");

  function drawMap() {
    const svg = $("#mpRadar svg"); if (!svg || !S.data) return;
    svg.setAttribute("translate", "no");
    $("#mpRadar img").src = `/api/radar/${S.map}${S.layer ? "?layer=" + S.layer : ""}`;
    const zs = zonesHere(), Q = S.quiz, quiz = S.mode === "quiz" && Q && !Q.done;
    let h = "";
    for (const z of zs) {
      let cls = "mp-z" + (z.key ? " key" : ""), style = "";
      if (S.mode === "stats") {
        const s = duel(z.id);
        if (s.n >= MIN_DUELS) style = `--zc:${kdColor(s)};--za:${(0.28 + Math.min(1, s.n / 12) * 0.42).toFixed(2)}`;
        else cls += " few";
      }
      if (quiz) {
        const cur = Q.items[Q.i];
        if (Q.type === "name" && z.id === cur.id) cls += " ask";
        if (Q.answered) {
          if (z.id === cur.id) cls += " right";
          else if (Q.picked && z.id === Q.picked) cls += " wrong";
        }
      } else {
        if (z.id === S.sel) cls += " sel";
        if (S.sel && z.id !== S.sel && S.mode === "explore") cls += " dim";
      }
      if (z.id === S.hover && !quiz) cls += " hov";
      h += `<path class="${cls}" data-id="${esc(z.id)}" d="${pathOf(z)}"${style ? ` style="${style}"` : ""}/>`;
    }
    // Nombres: primero sitios y spawns, luego las zonas grandes; si un nombre pisa otro, se ve al pasar el ratón
    if (!quiz) {
      const placed = [];
      const order = [...zs].sort((a, b) => (b.id === S.sel) - (a.id === S.sel) || (b.key - a.key) || (b.area - a.area));
      for (const z of order) {
        const t = N(z), fs = z.key ? 21 : 16.5, sub = S.mode === "stats" && duel(z.id).n >= MIN_DUELS ? `K/D ${kdTxt(duel(z.id))}` : "";
        const w = t.length * fs * 0.56 + 10, hh = fs + (sub ? 15 : 4);
        const [x, y] = z.label, box = [x - w / 2, y - hh / 2, x + w / 2, y + hh / 2];
        const hidden = placed.some(b => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]);
        if (!hidden) placed.push(box);
        h += `<g class="mp-lb${z.key ? " key" : ""}${hidden ? " hid" : ""}${z.id === S.hover ? " hov" : ""}${S.sel && z.id !== S.sel && S.mode === "explore" ? " dim" : ""}" data-for="${esc(z.id)}">` +
          `<text x="${x}" y="${sub ? y - 4 : y + fs * 0.35}" style="font-size:${fs}px">${esc(t)}</text>` +
          (sub ? `<text class="sub" x="${x}" y="${y + 13}">${sub}</text>` : "") + `</g>`;
      }
    } else if (Q.answered) {
      // Al responder: el nombre de la buena y, si fallaste, de la que marcaste
      for (const id of [Q.items[Q.i].id, Q.picked].filter((v, i, a) => v && a.indexOf(v) === i)) {
        const z = zs.find(q => q.id === id) || S.data.byId[id]; if (!z || z.lvl !== S.layer) continue;
        const [x, y] = z.label, ok = id === Q.items[Q.i].id;
        h += `<g class="mp-lb key ${ok ? "ok" : "ko"}"><text x="${x}" y="${y + 7}" style="font-size:22px">${esc(N(z))}</text></g>`;
      }
      if (Q.click) h += `<circle class="mp-click" cx="${Q.click[0]}" cy="${Q.click[1]}" r="9"/>`;
    }
    if (S.mode === "deaths") h += deathsLayer();
    svg.innerHTML = h;
  }

  // Flechas del rival a ti: grosor según las veces; la elegida, con el resto de muertes de ese sitio
  function deathsLayer() {
    if (!S.dz) return "";
    const all = dzSpots(), max = Math.max(1, ...all.map(s => s.n));
    const vis = (S.dzAll ? all : all.slice(0, DZ_TOP)).filter(s => s.pv[2] === S.layer || s.pa[2] === S.layer);
    const sel = S.dzSel != null ? all.find(s => s.i === S.dzSel) : null;
    let h = `<defs><marker id="dzArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" class="dz-head"/></marker></defs>`;
    if (sel) {
      for (const o of sel.others) {
        if (o[2] !== S.layer && o[5] !== S.layer) continue;
        h += `<line class="dz-other" x1="${o[3]}" y1="${o[4]}" x2="${o[0]}" y2="${o[1]}"/><circle class="dz-o-you" cx="${o[0]}" cy="${o[1]}" r="4"/>`;
      }
    }
    for (const s of [...vis].sort((a, b) => (a.i === S.dzSel) - (b.i === S.dzSel))) {
      const on = s.i === S.dzSel, w = (2 + 5 * s.n / max).toFixed(1);
      const [vx, vy] = s.pv, [ax, ay] = s.pa, d = Math.hypot(vx - ax, vy - ay) || 1;
      const ex = vx - (vx - ax) / d * 9, ey = vy - (vy - ay) / d * 9;   // la punta antes de tu círculo
      h += `<g class="dz-spot${on ? " sel" : sel ? " dim" : ""}" data-dz="${s.i}"><title>${esc(dzTitle(s))}</title>
        <line class="dz-hit" x1="${ax}" y1="${ay}" x2="${vx}" y2="${vy}"/>
        <line class="dz-line" x1="${ax}" y1="${ay}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" style="stroke-width:${w}" marker-end="url(#dzArrow)"/>
        <circle class="dz-them" cx="${ax}" cy="${ay}" r="${on ? 9 : 6.5}"/><circle class="dz-you" cx="${vx}" cy="${vy}" r="${on ? 9 : 6.5}"/>
        ${on || s.n >= 3 ? `<text class="dz-n" x="${vx}" y="${vy - 13}">${s.n}×</text>` : ""}</g>`;
    }
    return h;
  }
  const zn = id => { const z = id && S.data && S.data.byId[id]; return z ? N(z) : L("sin nombre", "unnamed"); };
  const dzTitle = s => L(`Tú en ${zn(s.you)} · el rival en ${zn(s.them)}`, `You at ${zn(s.you)} · enemy at ${zn(s.them)}`) + ` · ${veces(s.n)}`;
  const WEAP = w => (typeof weaponName === "function" ? weaponName(w) : String(w || "").toUpperCase());

  function setHover(id) {
    if (id === S.hover) return;
    S.hover = id;
    const svg = $("#mpRadar svg");
    svg.querySelectorAll(".hov").forEach(e => e.classList.remove("hov"));
    if (id) svg.querySelectorAll(`[data-id="${CSS.escape(id)}"], [data-for="${CSS.escape(id)}"]`).forEach(e => e.classList.add("hov"));
    document.querySelectorAll("#mpSide .mp-item").forEach(r => r.classList.toggle("hov", r.dataset.id === id));
  }

  function tip(e, id) {
    const el = $("#mpTip"), quiz = S.mode === "quiz" && S.quiz && !S.quiz.done;
    if (!id || quiz) { el.hidden = true; return; }
    const z = S.data.byId[id]; if (!z) { el.hidden = true; return; }
    let html = `<b translate="no">${esc(N(z))}</b>${ALT(z) ? `<small translate="no">${esc(ALT(z))}</small>` : ""}`;
    if (S.mode === "stats") {
      const s = duel(id);
      html += s.n ? `<span>${nf(s.k)} kills · ${nf(s.d)} muertes · K/D ${kdTxt(s)}</span>` : `<span class="muted">Sin duelos tuyos aquí</span>`;
    }
    el.innerHTML = html; el.hidden = false;
    const r = $("#mpRadar").getBoundingClientRect(), tw = el.offsetWidth, th = el.offsetHeight;
    let x = e.clientX - r.left + 14, y = e.clientY - r.top + 14;
    if (x + tw > r.width - 6) x = e.clientX - r.left - tw - 14;
    if (y + th > r.height - 6) y = e.clientY - r.top - th - 14;
    el.style.transform = `translate(${Math.max(4, x)}px, ${Math.max(4, y)}px)`;
  }

  function drawLegend() {
    const el = $("#mpLegend");
    if (S.mode === "stats") {
      el.innerHTML = `<span class="mp-scale"><i></i><em>Pierdes más duelos</em><em>Igualado</em><em>Ganas más duelos</em></span>` +
        `<span><i class="mp-few"></i>Menos de ${MIN_DUELS} duelos</span>`;
    } else if (S.mode === "deaths") {
      el.innerHTML = `<span><i class="dz-k-you"></i>Dónde estabas</span><span><i class="dz-k-them"></i>El rival que te mató</span><span class="muted">Grosor: veces que te pasó</span>`;
    } else if (S.mode === "explore") {
      el.innerHTML = `<span><i class="mp-key"></i>Sitios y spawns</span><span><i class="mp-zone"></i>Zonas</span>` +
        `<span class="muted">Pasa el ratón por el mapa o busca una zona</span>`;
    } else el.innerHTML = "";
  }

  // ------------------------------------------------------------ panel lateral
  function drawSide() {
    const side = $("#mpSide"); if (!S.data) return;
    if (S.mode === "quiz") { drawQuiz(); return; }
    if (S.mode === "stats") { drawStats(); return; }
    if (S.mode === "deaths") { drawDeaths(); return; }
    let h = "";
    if (S.sel) {
      const z = S.data.byId[S.sel], s = duel(S.sel), layers = (S.data.radar_layers || [""]).length > 1;
      h += `<div class="mp-detail">
        <button class="btn sm ghost mp-back" data-act="back">← Todas las zonas</button>
        <h3 translate="no">${esc(N(z))}</h3>
        <p class="mp-alt">${[ALT(z) && `<span translate="no">${esc(ALT(z))}</span>`, z.key && "<span>zona clave</span>", layers && `<span>${z.lvl ? "piso inferior" : "piso superior"}</span>`].filter(Boolean).join(" · ")}</p>
        ${S.stats && S.stats.matches ? (s.n ? `<div class="mp-mini"><span><b>${nf(s.k)}</b> kills</span><span><b>${nf(s.d)}</b> muertes</span><span><b>${kdTxt(s)}</b> K/D</span></div>
          <p class="muted">Tus duelos aquí en ${nf(S.stats.matches)} ${S.stats.matches === 1 ? "demo analizada" : "demos analizadas"}.</p>`
          : `<p class="muted">No tienes duelos en esta zona en tus demos de ${esc(MAP_NAME(S.map))}.</p>`) : ""}
        <div id="mpLu"></div>
      </div>`;
    }
    h += `<input type="search" class="mp-search" id="mpSearch" placeholder="Buscar zona (en español o inglés)…" value="${esc(S.q)}" aria-label="Buscar zona">`;
    side.innerHTML = h + `<div id="mpList"></div>`;
    drawList();
    $("#mpSearch").oninput = e => { S.q = e.target.value; drawList(); };
    if (S.sel) lineupsHere();
  }

  function drawList() {
    const box = $("#mpList"); if (!box) return;
    const q = norm(S.q), layers = (S.data.radar_layers || [""]);
    const match = z => !q || norm(z.es).includes(q) || norm(z.en).includes(q) || norm(z.id).includes(q);
    const sortZ = (a, b) => (b.key - a.key) || N(a).localeCompare(N(b));
    let h = "";
    for (const l of layers) {
      const zs = S.data.zones.filter(z => z.lvl === l && match(z)).sort(sortZ);
      if (!zs.length) continue;
      if (layers.length > 1) h += `<div class="mp-group">${l ? "Piso inferior" : "Piso superior"}</div>`;
      h += zs.map(z => `<button class="mp-item${z.key ? " mp-main" : ""}${z.id === S.sel ? " on" : ""}" data-id="${esc(z.id)}" data-l="${z.lvl}" translate="no">
        <b>${esc(N(z))}</b><small>${esc(ALT(z))}</small></button>`).join("");
    }
    box.innerHTML = h || `<div class="empty">Ninguna zona se llama así.</div>`;
  }
  const norm = s => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

  // Lineups de profesionales que caen en la zona elegida (pestaña Lineups)
  async function lineupsHere() {
    const box = $("#mpLu"); if (!box) return;
    if (S.luFor !== S.map) {
      S.luFor = S.map; S.lu = null;
      try {
        const sum = await api("/api/lineups");
        const m = (sum.maps || []).find(x => x.map === S.map);
        if (m && m.lineups > 0) S.lu = await api(`/api/lineups/map/${S.map}`);
      } catch { S.lu = null; }
    }
    const b2 = $("#mpLu"); if (!b2 || !S.lu || !S.lu.targets || !S.sel) return;
    const sel = S.sel;
    const ts = S.lu.targets.filter(t => (C().at(S.map, t.x, t.y, t.lower ? "lower" : "") || {}).id === sel);
    const n = ts.reduce((a, t) => a + t.lineups.length, 0);
    if (!n) return;
    b2.innerHTML = `<div class="mp-lu"><span><b>${nf(n)}</b> ${n === 1 ? "lineup de profesionales cae" : "lineups de profesionales caen"} aquí</span>
      <button class="btn sm" data-act="lineups">Ver en Lineups</button></div>`;
  }

  function drawStats() {
    const side = $("#mpSide"), st = S.stats;
    if (!st) { side.innerHTML = `<div class="loading">Mirando tus demos…</div>`; return; }
    if (!st.matches) {
      side.innerHTML = `<div class="mp-emptybox"><h3>Aún no hay demos de ${esc(MAP_NAME(S.map))}</h3>
        <p>Cuando analices demos de este mapa verás en qué zonas ganas los duelos y en cuáles los pierdes.</p></div>`;
      return;
    }
    const rows = uniq().map(z => ({ z, s: duel(z.id) })).filter(r => r.s.n).sort((a, b) => b.s.n - a.s.n);
    const ok = rows.filter(r => r.s.n >= MIN_DUELS);
    const worst = [...ok].sort((a, b) => (a.s.k - a.s.d) - (b.s.k - b.s.d))[0];
    const best = [...ok].sort((a, b) => (b.s.k - b.s.d) - (a.s.k - a.s.d))[0];
    const max = Math.max(1, ...rows.map(r => r.s.n));
    let h = `<div class="mp-sum"><b>${nf(st.matches)}</b> <span>${st.matches === 1 ? "demo analizada" : "demos analizadas"} en ${esc(MAP_NAME(S.map))}</span>${S.side ? `<span class="mp-side-tag"> · ${S.side}</span>` : ""}</div>`;
    if (best && best.s.k > best.s.d) h += `<div class="mp-hl good"><small>Tu mejor zona</small><b translate="no">${esc(N(best.z))}</b><span>${nf(best.s.k)} kills · ${nf(best.s.d)} muertes</span></div>`;
    if (worst && worst.s.d > worst.s.k) h += `<div class="mp-hl bad"><small>Donde más pierdes</small><b translate="no">${esc(N(worst.z))}</b><span>${nf(worst.s.k)} kills · ${nf(worst.s.d)} muertes</span></div>`;
    h += `<div class="mp-rows">` + (rows.length ? rows.map(({ z, s }) => `<button class="mp-item mp-row${z.id === S.sel ? " on" : ""}" data-id="${esc(z.id)}" data-l="${z.lvl}">
        <span class="mp-rn"><b translate="no">${esc(N(z))}</b><small>${nf(s.k)} · ${nf(s.d)}</small></span>
        <span class="mp-bar" title="${nf(s.k)} kills · ${nf(s.d)} muertes"><i class="k" style="width:${(100 * s.k / max).toFixed(1)}%"></i><i class="d" style="width:${(100 * s.d / max).toFixed(1)}%"></i></span>
        <span class="mp-kd${s.n < MIN_DUELS ? " few" : ""}" style="--zc:${kdColor(s)}">${kdTxt(s)}</span></button>`).join("")
      : `<div class="empty">No tienes duelos con este lado.</div>`) + `</div>`;
    h += `<p class="aim-note">Barras: verde, tus kills; roja, tus muertes en esa zona. El color del mapa sale del K/D (con menos de ${MIN_DUELS} duelos no se colorea).</p>`;
    side.innerHTML = h;
  }

  function drawDeaths() {
    const side = $("#mpSide"), d = S.dz;
    if (!d) { side.innerHTML = `<div class="loading">Juntando tus muertes…</div>`; return; }
    const h0 = d.heights || {};
    const prog = h0.running ? `<p class="aim-note">${L(`Preparando las alturas del mapa con tus demos… ${h0.done || 0} de ${h0.total || "?"}`, `Working out the map heights from your demos… ${h0.done || 0} of ${h0.total || "?"}`)}</p>` : "";
    if (!d.deaths) {
      side.innerHTML = `<div class="mp-emptybox"><h3>${L(`Aún no hay muertes tuyas en ${esc(MAP_NAME(S.map))}`, `No deaths of yours on ${esc(MAP_NAME(S.map))} yet`)}</h3>
        <p>Salen de las demos analizadas de este mapa. Cuando tengas alguna verás dónde te matan y desde dónde, y podrás practicarlo.</p></div>${prog}`;
      return;
    }
    const all = dzSpots(), list = S.dzAll ? all : all.slice(0, DZ_TOP);
    const sel = S.dzSel != null ? all.find(s => s.i === S.dzSel) : null;
    const sides = S.side ? [S.side] : ["T", "CT"];
    const setup = S.dzShoot ? d.setup_shoot : d.setup;
    let h = `<div class="mp-sum"><b>${nf(d.deaths)}</b> <span>${EN() ? `${d.deaths === 1 ? "death" : "deaths"} in ${nf(d.matches)} ${esc(MAP_NAME(S.map))} ${d.matches === 1 ? "demo" : "demos"}` : `${d.deaths === 1 ? "muerte" : "muertes"} en ${nf(d.matches)} ${d.matches === 1 ? "demo" : "demos"} de ${esc(MAP_NAME(S.map))}`}</span>${S.side ? `<span class="mp-side-tag"> · ${S.side}</span>` : ""}</div>${prog}`;
    if (sel) {
      const ws = sel.weapons.map(([w, n]) => `${esc(WEAP(w))}${n > 1 ? " ×" + n : ""}`).join(" · ");
      h += `<div class="mp-detail dz-detail">
        <button class="btn sm ghost mp-back" data-act="dzback">← Todos los sitios</button>
        <h3><span translate="no">${esc(zn(sel.you))}</span> <small>← <span translate="no">${esc(zn(sel.them))}</span></small></h3>
        <p class="mp-alt">${[`<span>${veces(sel.n)}</span>`, sel.side && `<span>${L("de", "as")} ${sel.side}</span>`, `<span>${L("a", "from")} ${nf(Math.round(sel.dist * 0.0254))} m</span>`, sel.hs && `<span>${L(`${sel.hs} en la cabeza`, `${sel.hs} headshot${sel.hs === 1 ? "" : "s"}`)}</span>`].filter(Boolean).join(" · ")}</p>
        ${ws ? `<p class="muted">${L("Con", "With")} ${ws}</p>` : ""}
        ${sel.line ? `<div class="dz-step"><b>Pega esto en la consola</b><small>Te lleva a tu sitio mirando a donde estaba el rival, y pone el bot en el suyo.</small>
            <div class="bd-code"><code>${esc(sel.line)}</code><button class="btn sm primary" data-dzcopy="line">Copiar</button></div></div>
          <details class="dz-more"><summary>Si el bot no aparece en su sitio</summary>
            <ol><li>Pega esto: te lleva al sitio del rival mirando al suelo.<div class="bd-code"><code>${esc(sel.bot)}</code><button class="btn sm" data-dzcopy="bot">Copiar</button></div></li>
              <li>${L("Escribe <code>bot_place</code> (pone el bot donde miras).", "Type <code>bot_place</code> (puts the bot where you're looking).")}</li>
              <li>Vuelve a tu sitio:<div class="bd-code"><code>${esc(sel.go)}</code><button class="btn sm" data-dzcopy="go">Copiar</button></div></li></ol>
            <p class="aim-note">${L("Si apareces dentro del suelo o de una pared, escribe <code>noclip</code>, colócate y vuelve a escribirlo.", "If you end up inside the floor or a wall, type <code>noclip</code>, move into place and type it again.")}</p></details>`
          : `<p class="muted">No hay altura para este sitio en tus demos: ve tú a mano (las demos nuevas ya la guardan).</p>`}
        <button class="btn sm ghost" data-act="dzmatch" data-m="${sel.match}" data-r="${sel.round || 1}" data-t="${sel.tick || ""}">Ver cómo pasó en Replay</button>
      </div>`;
    } else {
      h += `<div class="dz-setup"><b>1 · Prepara tu servidor</b>
        <small>${L(`En CS2: Jugar → Practicar con bots (o un servidor local) en ${esc(MAP_NAME(S.map))}, abre la consola y pega la línea del lado que vas a practicar. Solo funciona en tu servidor: usa sv_cheats.`,
          `In CS2: Play → Practice with bots (or a local server) on ${esc(MAP_NAME(S.map))}, open the console and paste the line for the side you'll practise. Only works on your own server: it uses sv_cheats.`)}</small>
        ${sides.map(sd => `<div class="bd-code"><code>${esc(setup[sd])}</code><button class="btn sm primary" data-dzsetup="${sd}">${L("Copiar", "Copy")} (${sd})</button></div>`).join("")}
        <label class="switch"><input type="checkbox" id="dzShoot" ${S.dzShoot ? "checked" : ""}> Que el bot dispare (se queda quieto, pero te dispara)</label></div>
        <div class="dz-head2"><b>2 · Elige un sitio</b><small>De más a menos veces. Copia su línea y pégala en la consola.</small></div>`;
      h += `<div class="mp-rows">` + (list.length ? list.map(s => `<div class="mp-item dz-row" data-dz="${s.i}" role="button" tabindex="0">
          <span class="mp-rn"><b translate="no">${esc(zn(s.you))}</b><small><span>← </span><span translate="no">${esc(zn(s.them))}</span>${s.side && !S.side ? ` · ${s.side}` : ""}${s.weapons[0] ? ` · ${esc(WEAP(s.weapons[0][0]))}` : ""}</small></span>
          <span class="dz-cnt">${s.n}×</span>
          ${s.line ? `<button class="btn sm" data-dzcopy-i="${s.i}" title="Copiar la línea para la consola">Copiar</button>` : `<span class="muted dz-noz" title="Sin altura: ve a mano">—</span>`}</div>`).join("")
        : `<div class="empty">No te han matado con este lado.</div>`) + `</div>`;
      if (all.length > DZ_TOP) h += `<button class="btn sm ghost dz-all" data-act="dzall">${S.dzAll ? L("Ver menos", "Show fewer") : L(`Ver todos (${all.length})`, `Show all (${all.length})`)}</button>`;
    }
    side.innerHTML = h;
    const sh = $("#dzShoot"); if (sh) sh.onchange = e => { S.dzShoot = e.target.checked; save(); drawDeaths(); };
  }
  function dzCopy(text) {
    const ok = () => toast("Copiado: pégalo en la consola de CS2");
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(ok, () => toast("No se pudo copiar: selecciónalo a mano"));
    else { const t = document.createElement("textarea"); t.value = text; document.body.appendChild(t); t.select(); try { document.execCommand("copy"); ok(); } catch { } t.remove(); }
  }
  function dzSelect(i) {
    const s = ((S.dz && S.dz.spots) || [])[i]; if (!s) return;
    S.dzSel = S.dzSel === i ? null : i;
    if (S.dzSel != null && s.pv[2] !== S.layer && (S.data.radar_layers || [""]).includes(s.pv[2])) S.layer = s.pv[2];
    render();
  }

  // ------------------------------------------------------------ práctica
  const records = () => { try { return JSON.parse(localStorage.getItem(REC_KEY)) || {}; } catch { return {}; } };
  function shuffle(a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }

  function startQuiz() {
    const pool = shuffle(uniq().filter(z => (S.data.radar_layers || [""]).includes(z.lvl)));
    const items = pool.slice(0, Math.min(QN, pool.length));
    S.quiz = { type: S.qtype, items, i: 0, ok: 0, answered: false, picked: null, click: null, misses: [], done: false };
    prepQuestion();
  }
  function prepQuestion() {
    const Q = S.quiz, cur = Q.items[Q.i];
    Q.answered = false; Q.picked = null; Q.click = null;
    if (cur.lvl !== S.layer) S.layer = cur.lvl;
    if (Q.type === "name") {
      const others = shuffle(uniq().filter(z => z.id !== cur.id && N(z) !== N(cur))).slice(0, 3);
      Q.opts = shuffle([cur, ...others]);
    }
    render();
  }
  function answer(id, click) {
    const Q = S.quiz; if (!Q || Q.answered || Q.done) return;
    const cur = Q.items[Q.i];
    Q.answered = true; Q.picked = id; Q.click = click || null;
    const good = id === cur.id || (id && N(S.data.byId[id]) === N(cur));
    if (good) Q.ok++; else Q.misses.push(cur);
    Q.good = good;
    drawMap(); drawQuiz();
    clearTimeout(Q.t);
    if (good) Q.t = setTimeout(next, 1100);
  }
  function next() {
    const Q = S.quiz; if (!Q) return;
    clearTimeout(Q.t);
    if (Q.i + 1 >= Q.items.length) {
      Q.done = true;
      const r = records(), k = `${S.map}:${Q.type}`;
      Q.best = r[k] || 0;
      if (Q.ok > Q.best) { r[k] = Q.ok; try { localStorage.setItem(REC_KEY, JSON.stringify(r)); } catch { } }
      render();
      return;
    }
    Q.i++; prepQuestion();
  }

  function drawQuiz() {
    const side = $("#mpSide"), Q = S.quiz, rec = records();
    if (!Q) {
      const best = t => rec[`${S.map}:${t}`];
      side.innerHTML = `<div class="mp-quiz-start">
        <h3>Aprende los callouts de ${esc(MAP_NAME(S.map))}</h3>
        <p class="muted"><span>${QN} preguntas con las zonas del mapa.</span> <span>${C().lang() === "en" ? "Los nombres salen en inglés (puedes cambiarlo arriba)." : "Los nombres salen en español (puedes cambiarlo arriba)."}</span></p>
        <div class="mp-qtypes">${QTYPES.map(([v, l]) => `<button class="mp-qtype${v === S.qtype ? " on" : ""}" data-qt="${v}">
          <b>${l}</b><small>${v === "find" ? "Te digo un nombre y lo marcas en el mapa" : "Te enseño una zona y eliges su nombre"}</small>
          ${best(v) != null ? `<em>Récord ${best(v)}/${QN}</em>` : ""}</button>`).join("")}</div>
        <button class="btn primary" data-act="start">Empezar</button>
      </div>`;
      return;
    }
    if (Q.done) {
      const pct = Q.ok / Q.items.length, msg = pct === 1 ? "¡Perfecto! Te sabes el mapa." : pct >= 0.7 ? "Muy bien, ya casi lo tienes." : pct >= 0.4 ? "Vas bien: repite para fijarlos." : "Toca repasar: mira el mapa en Explorar y vuelve a probar.";
      side.innerHTML = `<div class="mp-quiz-end">
        <div class="mp-score"><b>${Q.ok}</b><span>/ ${Q.items.length}</span></div>
        <p>${msg}${Q.ok > Q.best ? ` <em class="mp-new">Nuevo récord</em>` : Q.best ? ` <span class="muted">Récord: ${Q.best}/${QN}</span>` : ""}</p>
        ${Q.misses.length ? `<div class="mp-miss"><small>Repasa</small>${Q.misses.map(z => `<span translate="no"><b>${esc(N(z))}</b>${ALT(z) ? " · " + esc(ALT(z)) : ""}</span>`).join("")}</div>` : ""}
        <div class="mp-actions"><button class="btn primary" data-act="start">Otra vez</button><button class="btn ghost" data-act="explore">Ver el mapa</button></div>
      </div>`;
      return;
    }
    const cur = Q.items[Q.i], multi = (S.data.radar_layers || [""]).length > 1;
    const dots = Q.items.map((_, i) => `<i class="${i < Q.i || (i === Q.i && Q.answered) ? (i === Q.i ? (Q.good ? "ok" : "ko") : (Q.misses.includes(Q.items[i]) ? "ko" : "ok")) : i === Q.i ? "cur" : ""}"></i>`).join("");
    let h = `<div class="mp-quiz"><div class="mp-prog">${dots}</div><div class="mp-qhead"><span>Pregunta ${Q.i + 1} de ${Q.items.length}</span><span>${Q.ok} ${Q.ok === 1 ? "acierto" : "aciertos"}</span></div>`;
    if (Q.type === "find") {
      h += `<p class="mp-ask">¿Dónde está</p><h3 class="mp-target" translate="no">${esc(N(cur))}?</h3>` +
        (multi ? `<p class="muted">${cur.lvl ? "En el piso inferior" : "En el piso superior"}</p>` : "") +
        (!Q.answered ? `<p class="muted">Haz clic en el mapa.</p>` : "");
    } else {
      h += `<p class="mp-ask">¿Cómo se llama la zona marcada?</p><div class="mp-opts">` +
        Q.opts.map((z, i) => `<button translate="no" class="mp-opt${Q.answered ? (z.id === cur.id ? " right" : z.id === Q.picked ? " wrong" : "") : ""}" data-opt="${esc(z.id)}"${Q.answered ? " disabled" : ""}><kbd>${i + 1}</kbd>${esc(N(z))}</button>`).join("") + `</div>`;
    }
    if (Q.answered) {
      const picked = Q.picked && S.data.byId[Q.picked];
      h += Q.good ? `<p class="mp-fb ok">¡Correcto!</p>`
        : `<p class="mp-fb ko">${Q.type === "find" ? (picked ? `<span>Eso es</span> <b translate="no">${esc(N(picked))}</b>.` : "<span>Ahí no hay ninguna zona.</span>") : "<span>No es esa.</span>"} <span>La buena está en verde.</span></p>`;
      h += `<button class="btn primary" data-act="next">${Q.i + 1 >= Q.items.length ? "Ver resultado" : "Siguiente"} <kbd>Intro</kbd></button>`;
    }
    h += `<button class="btn sm ghost mp-quit" data-act="quit">Salir de la práctica</button></div>`;
    side.innerHTML = h;
  }

  // ------------------------------------------------------------ eventos
  function svgPoint(e) {
    const r = $("#mpRadar svg").getBoundingClientRect();
    return [(e.clientX - r.left) / r.width * 1024, (e.clientY - r.top) / r.height * 1024];
  }
  function select(id, lvl) {
    if (lvl != null && lvl !== S.layer && (S.data.radar_layers || [""]).includes(lvl)) S.layer = lvl;
    S.sel = S.sel === id ? null : id;
    render();
  }

  function bind() {
    const radar = $("#mpRadar");
    radar.addEventListener("mousemove", e => {
      const p = e.target.closest("[data-id]");
      const id = p ? p.dataset.id : null;
      setHover(S.mode === "quiz" && S.quiz && !S.quiz.done ? null : id);
      tip(e, id);
    });
    radar.addEventListener("mouseleave", () => { setHover(null); $("#mpTip").hidden = true; });
    radar.addEventListener("click", e => {
      if (!S.data) return;
      if (S.mode === "quiz") {
        const Q = S.quiz;
        if (!Q || Q.done || Q.type !== "find" || Q.answered) return;
        const [x, y] = svgPoint(e), z = C().at(S.map, x, y, S.layer);
        answer(z ? z.id : null, [x, y]);
        return;
      }
      if (S.mode === "deaths") {
        const g = e.target.closest("[data-dz]");
        if (g) dzSelect(+g.dataset.dz);
        else if (S.dzSel != null) { S.dzSel = null; render(); }
        return;
      }
      const p = e.target.closest("[data-id]");
      if (p) select(p.dataset.id);
      else if (S.sel) { S.sel = null; render(); }
    });
    const side = $("#mpSide");
    side.addEventListener("click", e => {
      const cp = e.target.closest("[data-dzcopy-i]");
      if (cp) { const s = S.dz.spots[+cp.dataset.dzcopyI]; if (s && s.line) dzCopy(s.line); return; }
      const c2 = e.target.closest("[data-dzcopy]");
      if (c2) { const s = S.dz.spots[S.dzSel]; if (s) dzCopy(s[c2.dataset.dzcopy]); return; }
      const su = e.target.closest("[data-dzsetup]");
      if (su) { dzCopy((S.dzShoot ? S.dz.setup_shoot : S.dz.setup)[su.dataset.dzsetup]); return; }
      const dr = e.target.closest(".dz-row");
      if (dr) { dzSelect(+dr.dataset.dz); return; }
      const it = e.target.closest(".mp-item");
      if (it) { select(it.dataset.id, it.dataset.l); return; }
      const qt = e.target.closest("[data-qt]");
      if (qt) { S.qtype = qt.dataset.qt; save(); drawQuiz(); return; }
      const op = e.target.closest("[data-opt]");
      if (op) { answer(op.dataset.opt); return; }
      const a = e.target.closest("[data-act]"); if (!a) return;
      const act = a.dataset.act;
      if (act === "back") { S.sel = null; render(); }
      else if (act === "start") startQuiz();
      else if (act === "next") next();
      else if (act === "quit") { S.quiz = null; render(); }
      else if (act === "explore") { S.quiz = null; S.mode = "explore"; save(); loadList(); }
      else if (act === "lineups" && window.Lineups && Lineups.open) Lineups.open(S.map);
      else if (act === "dzback") { S.dzSel = null; render(); }
      else if (act === "dzall") { S.dzAll = !S.dzAll; render(); }
      else if (act === "dzmatch" && window.Replay) Replay.open(+a.dataset.m, +a.dataset.r || 1, a.dataset.t ? { tick: Math.max(0, +a.dataset.t - 320), follow: true, play: true } : { follow: true });
    });
    side.addEventListener("mouseover", e => { const it = e.target.closest(".mp-item"); setHover(it && it.dataset.l === S.layer ? it.dataset.id : null); });
    side.addEventListener("mouseleave", () => setHover(null));
    document.addEventListener("keydown", e => {
      if (!S.visible || document.querySelector("dialog[open]") || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) return;
      const Q = S.quiz;
      if (S.mode === "quiz" && Q && !Q.done) {
        if (Q.answered && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); next(); }
        else if (!Q.answered && Q.type === "name" && /^[1-4]$/.test(e.key) && Q.opts[+e.key - 1]) answer(Q.opts[+e.key - 1].id);
      } else if (e.key === "Escape" && S.dzSel != null && S.mode === "deaths") { S.dzSel = null; render(); }
      else if (e.key === "Escape" && S.sel) { S.sel = null; render(); }
    });
    document.addEventListener("callouts-lang", () => {
      seg($("#mpLang"), [["es", "Español"], ["en", "Inglés"]], C().lang(), v => C().setLang(v));
      if (S.data) render();
    });
  }

  window.Mapas = {
    visible(v) {
      S.visible = v;
      if (!v) { if (S.quiz) clearTimeout(S.quiz.t); return; }
      if (!S.inited) { S.inited = true; bind(); }
      S.statsFor = S.luFor = S.dzFor = null;   // al volver a la pestaña: por si hay demos o lineups nuevos
      loadList();
    },
    // Desde Ctrl+K u otras pestañas: abrir un mapa y un modo
    open(o = {}) {
      if (o.map) S.map = o.map;
      if (o.mode) { S.mode = o.mode; S.quiz = null; }
      save();
      if (location.hash === "#mapas" && S.visible) loadList(); else location.hash = "#mapas";
    },
  };
  if (location.hash === "#mapas") window.Mapas.visible(true);
})();
