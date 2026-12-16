"use strict";
// =====================================================================
// Resumen del año («Wrapped»): tarjeta en Extras, aviso en Estadísticas en diciembre y enero, y el año en
// diapositivas a pantalla completa (←/→, clic a los lados, Esc) con una tarjeta PNG para compartir al final.
// Usa app.js ($, api, esc, MAPS, toast), analysis.js (thou, dec, sgn, shortDate, cardDownload, rr, themeRGB,
// premierTier) y buscador.js (WNAME) / replay.js (Replay.open).
// =====================================================================
const Wrapped = (() => {
  let D = null, idx = 0, timer = null, paused = false;
  const SLIDE_MS = 8000;
  const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  // Frases con negritas dentro: el traductor de la página va nodo a nodo, así que se escriben en los dos idiomas
  const EN = () => window.I18N && I18N.lang === "en", wL = (es, en) => EN() ? en : es;
  const longDate = s => s ? new Date(s).toLocaleDateString(EN() ? "en-GB" : "es-ES", { day: "numeric", month: "long" }) : "";
  const hourTxt = h => h == null ? "" : h >= 6 && h < 13 ? wL("por la mañana", "in the morning") : h < 15 ? wL("a mediodía", "around midday") : h < 21 ? wL("por la tarde", "in the afternoon") : h < 24 && h >= 21 ? wL("por la noche", "in the evening") : wL("de madrugada", "late at night");
  const MONTH_EN = { enero: "January", febrero: "February", marzo: "March", abril: "April", mayo: "May", junio: "June", julio: "July", agosto: "August", septiembre: "September", octubre: "October", noviembre: "November", diciembre: "December" };
  const DAY_EN = { lunes: "Mondays", martes: "Tuesdays", "miércoles": "Wednesdays", jueves: "Thursdays", viernes: "Fridays", "sábado": "Saturdays", "sábados": "Saturdays", domingo: "Sundays", domingos: "Sundays" };

  async function get(year) {
    D = await api("/api/wrapped" + (year ? "?year=" + year : ""));
    return D;
  }

  // ---------- Tarjeta en Extras y aviso en Estadísticas
  async function loadCard() {
    const box = $("#wrapCard"); if (!box) return;
    let d;
    try { d = await get(); } catch { box.innerHTML = `<div class="empty">No se pudo preparar tu año.</div>`; return; }
    if (!d.ok) { box.innerHTML = `<div class="empty">Aún no hay partidas suficientes para un resumen del año.</div>`; return; }
    const T = d.totals;
    box.innerHTML = `<div class="wr-card">
      <div class="wr-card-big"><span class="wr-y">${d.year}</span><span class="wr-card-sub">${thou(T.matches)} partidas · ${dec(T.hours, 0)} horas · ${dec(T.winrate, 0)} % de victorias</span></div>
      <div class="wr-card-facts">
        ${d.premier ? `<span>Premier <b>${thou(d.premier.start)} → ${thou(d.premier.end)}</b></span>` : ""}
        ${d.best_map ? `<span>Tu mejor mapa <b>${esc(MAPS(d.best_map.map))}</b></span>` : ""}
        <span><b>${thou(T.aces)}</b> ACE · <b>${thou(T.k4)}</b> 4K</span>
      </div>
      <div class="wr-card-btns">${d.years.length > 1 ? `<select id="wrYear">${d.years.map(y => `<option${y === d.year ? " selected" : ""}>${y}</option>`).join("")}</select>` : ""}
        <button class="btn" id="wrOpen">▶ Ver tu año</button><button class="btn ghost" id="wrPng" title="Guardar la tarjeta del año en PNG">Tarjeta PNG</button></div>
    </div>`;
    $("#wrOpen").onclick = () => open($("#wrYear")?.value || d.year);
    $("#wrPng").onclick = async () => { await get($("#wrYear")?.value || d.year); savePng(); };
    const ys = $("#wrYear"); if (ys) ys.onchange = () => get(ys.value).then(() => loadCard.call(null));
  }
  function banner() {
    const now = new Date(), m = now.getMonth(), year = m === 0 ? now.getFullYear() - 1 : now.getFullYear();
    if (m !== 11 && m !== 0) return;
    const key = "cs2.wrapped.visto." + year;
    if (localStorage.getItem(key)) return;
    const host = $("#viewStats"); if (!host || $("#wrBanner")) return;
    const el = document.createElement("div");
    el.id = "wrBanner"; el.className = "wr-banner";
    el.innerHTML = `<span class="wr-banner-y">${year}</span><span><b>Tu año en CS2 ya está listo.</b> Partidas, horas, tu mejor jugada, tu némesis y más.</span>
      <button class="btn" id="wrBGo">▶ Ver tu año</button><button class="close" id="wrBX" title="Cerrar" aria-label="Cerrar">✕</button>`;
    host.insertBefore(el, host.children[2] || null);
    $("#wrBGo").onclick = () => { localStorage.setItem(key, "1"); el.remove(); open(year); };
    $("#wrBX").onclick = () => { localStorage.setItem(key, "1"); el.remove(); };
  }

  // ---------- Diapositivas
  function slides(d) {
    const T = d.totals, P = d.prev, S = [];
    S.push(["intro", `<div class="wr-kicker">Tu año en CS2</div><div class="wr-huge">${d.year}</div>
      <div class="wr-line" translate="no">${d.name ? `<b>${esc(d.name)}</b>, ` : ""}${wL(`jugaste <b>${thou(T.matches)}</b> partidas en <b>${d.days_played}</b> días.`, `you played <b>${thou(T.matches)}</b> matches on <b>${d.days_played}</b> days.`)}</div>
      <div class="wr-line" translate="no">${wL(`Eso son unas <b>${dec(T.hours, 0)} horas</b> dentro del servidor y <b>${thou(T.rounds)}</b> rondas.`, `That's about <b>${dec(T.hours, 0)} hours</b> in game and <b>${thou(T.rounds)}</b> rounds.`)}</div>`]);
    const wrDiff = P ? T.winrate - P.winrate : null;
    S.push(["win", `<div class="wr-kicker">Victorias</div><div class="wr-huge">${thou(T.wins)}</div>
      <div class="wr-line" translate="no">${wL(`Ganaste el <b>${dec(T.winrate, 1)} %</b> de tus partidas: ${T.wins} victorias, ${T.losses} derrotas${T.ties ? ` y ${T.ties} empates` : ""}.`, `You won <b>${dec(T.winrate, 1)}%</b> of your matches: ${T.wins} wins, ${T.losses} losses${T.ties ? ` and ${T.ties} draws` : ""}.`)}</div>
      <div class="wr-bar3"><i class="w" style="flex:${T.wins}"></i><i class="t" style="flex:${T.ties}"></i><i class="l" style="flex:${T.losses}"></i></div>
      ${wrDiff != null ? `<div class="wr-line muted" translate="no">${Math.abs(wrDiff) < 0.5 ? wL(`Igual que en ${d.year - 1}`, `Same as in ${d.year - 1}`) : wL(`${sgn(wrDiff, 1)} puntos que en ${d.year - 1} (${dec(P.winrate, 1)} %)`, `${sgn(wrDiff, 1)} points vs ${d.year - 1} (${dec(P.winrate, 1)}%)`)}.</div>` : ""}`]);
    S.push(["nums", `<div class="wr-kicker">Tus números</div>
      <div class="wr-tiles">
        <div><b>${thou(T.kills)}</b><span>bajas</span></div><div><b>${T.kd != null ? dec(T.kd, 2) : "—"}</b><span>K/D</span></div>
        <div><b>${T.hs != null ? dec(T.hs, 0) + " %" : "—"}</b><span>a la cabeza</span></div><div><b>${T.adr != null ? dec(T.adr, 0) : "—"}</b><span>ADR</span></div>
        <div><b>${T.rating != null ? dec(T.rating, 2) : "—"}</b><span>rating medio</span></div><div><b>${thou(T.mvps)}</b><span>MVP</span></div>
        <div class="gold"><b>${thou(T.aces)}</b><span>ACE</span></div><div><b>${thou(T.k4)}</b><span>4K</span></div>
      </div>
      ${P && P.kd && T.kd ? `<div class="wr-line muted">K/D en ${d.year - 1}: ${dec(P.kd, 2)} · rating ${P.rating != null ? dec(P.rating, 2) : "—"}</div>` : ""}`]);
    if (d.premier) {
      const p = d.premier, df = p.end - p.start, t = premierTier(p.peak);
      S.push(["premier", `<div class="wr-kicker">Premier</div>
        <div class="wr-prem"><span>${thou(p.start)}</span><span class="wr-arrow">→</span><span class="wr-prem-end" style="color:${premierTier(p.end).color}">${thou(p.end)}</span></div>
        <div class="wr-line" translate="no">${df >= 0 ? wL(`Subiste <b class="up">${thou(df)}</b> puntos`, `You climbed <b class="up">${thou(df)}</b> points`) : wL(`Bajaste <b class="down">${thou(-df)}</b> puntos`, `You dropped <b class="down">${thou(-df)}</b> points`)} ${wL(`en ${p.n} partidas con Premier.`, `over ${p.n} Premier matches.`)}</div>
        <div class="wr-line" translate="no">${wL("Tu máximo", "Your peak")}: <b style="color:${t.color}">${thou(p.peak)}</b>, ${wL("el", "on")} ${longDate(p.peak_at)}.${p.best_gain ? ` ${wL("Tu mejor subida en una partida", "Your best gain in one match")}: <b class="up">+${thou(p.best_gain)}</b>.` : ""}</div>
        ${spark(p.line)}`]);
    }
    if (d.maps.length) {
      const fav = d.maps[0], max = fav.n;
      S.push(["maps", `<div class="wr-kicker">Mapas</div>
        <div class="wr-line" translate="no">${wL(`Tu mapa: <b>${esc(MAPS(fav.map))}</b>, ${fav.n} partidas (${dec(fav.winrate, 0)} % ganadas).`, `Your map: <b>${esc(MAPS(fav.map))}</b>, ${fav.n} matches (${dec(fav.winrate, 0)}% won).`)}</div>
        ${d.best_map && d.best_map.map !== fav.map ? `<div class="wr-line" translate="no">${wL(`Donde mejor te fue: <b>${esc(MAPS(d.best_map.map))}</b>, ${dec(d.best_map.winrate, 0)} % de victorias.`, `Your best: <b>${esc(MAPS(d.best_map.map))}</b>, ${dec(d.best_map.winrate, 0)}% wins.`)}</div>` : d.best_map ? `<div class="wr-line">Y además es donde mejor te fue.</div>` : ""}
        <div class="wr-maps">${d.maps.slice(0, 6).map(m => `<div class="wr-map" title="${esc(MAPS(m.map))}: ${m.n} partidas, ${m.wins} ganadas (${dec(m.winrate, 0)} %)">
          <span>${esc(MAPS(m.map))}</span><span class="wr-mbar"><i style="width:${100 * m.n / max}%"></i></span><small>${m.n}</small></div>`).join("")}</div>
        ${d.worst_map ? `<div class="wr-line muted">El que se te atragantó: ${esc(MAPS(d.worst_map.map))} (${dec(d.worst_map.winrate, 0)} %).</div>` : ""}`]);
    }
    const mx = Math.max(...d.months, 1);
    S.push(["cal", `<div class="wr-kicker">Cuándo jugaste</div>
      <div class="wr-months">${d.months.map((n, i) => `<div class="wr-mo" title="${MES[i]}: ${n} partidas"><i style="height:${Math.max(n ? 4 : 0, 100 * n / mx)}%"></i><small>${MES[i]}</small></div>`).join("")}</div>
      <div class="wr-line" translate="no">${wL(`Tu mes fue <b>${esc(d.fav_month || "")}</b>. Juegas sobre todo los <b>${esc(d.fav_day || "")}</b> ${hourTxt(d.fav_hour)}.`, `Your month was <b>${esc(MONTH_EN[d.fav_month] || d.fav_month || "")}</b>. You mostly play on <b>${esc(DAY_EN[d.fav_day] || d.fav_day || "")}</b> ${hourTxt(d.fav_hour)}.`)}</div>
      ${d.busiest ? `<div class="wr-line" translate="no">${wL(`El ${longDate(d.busiest.date)} jugaste <b>${d.busiest.n}</b> partidas.`, `On ${longDate(d.busiest.date)} you played <b>${d.busiest.n}</b> matches.`)}</div>` : ""}`]);
    const sw = d.streaks.win, sl = d.streaks.loss;
    S.push(["streak", `<div class="wr-kicker">Rachas</div><div class="wr-huge">${sw.n}</div>
      <div class="wr-line" translate="no">${wL(`victorias seguidas, tu mejor racha (${shortDate(sw.from)} – ${shortDate(sw.to)}).`, `wins in a row, your best streak (${shortDate(sw.from)} – ${shortDate(sw.to)}).`)}</div>
      ${sl.n ? `<div class="wr-line muted" translate="no">${wL(`La peor: ${sl.n} derrotas seguidas (${shortDate(sl.from)} – ${shortDate(sl.to)}). Pasó.`, `The worst: ${sl.n} losses in a row (${shortDate(sl.from)} – ${shortDate(sl.to)}). It's over.`)}</div>` : ""}
      ${d.longest ? `<div class="wr-line" translate="no">${wL(`La partida más larga: ${esc(MAPS(d.longest.map))} ${d.longest.my_score}–${d.longest.enemy_score}, el ${longDate(d.longest.played_at)}.`, `The longest match: ${esc(MAPS(d.longest.map))} ${d.longest.my_score}–${d.longest.enemy_score}, on ${longDate(d.longest.played_at)}.`)}</div>` : ""}`]);
    if (d.nemesis || d.mates?.length || d.victim) {
      S.push(["people", `<div class="wr-kicker">La gente</div>
        ${d.mates?.length ? `<div class="wr-person"><span class="wr-tag">Compañero</span><b translate="no">${esc(d.mates[0].name)}</b><span translate="no">${wL(`${d.mates[0].n} partidas juntos, ${dec(d.mates[0].winrate, 0)} % ganadas`, `${d.mates[0].n} matches together, ${dec(d.mates[0].winrate, 0)}% won`)}</span></div>` : ""}
        ${d.nemesis ? `<div class="wr-person"><span class="wr-tag bad">Némesis</span><b translate="no">${esc(d.nemesis.name)}</b><span translate="no">${wL(`te mató ${d.nemesis.n} veces${d.nemesis.you_killed ? `; tú a él, ${d.nemesis.you_killed}` : ""}`, `killed you ${d.nemesis.n} times${d.nemesis.you_killed ? `; you got them ${d.nemesis.you_killed}` : ""}`)}</span></div>` : ""}
        ${d.victim ? `<div class="wr-person"><span class="wr-tag good">Tu víctima</span><b translate="no">${esc(d.victim.name)}</b><span translate="no">${wL(`cayó ${d.victim.n} veces ante ti`, `you killed them ${d.victim.n} times`)}</span></div>` : ""}
        <div class="wr-line muted">Sale de tus partidas con demo.</div>`]);
    }
    if (d.best_match || d.best_play) {
      const b = d.best_match, j = d.best_play;
      S.push(["best", `<div class="wr-kicker">Lo mejor del año</div>
        ${b ? `<div class="wr-best"><span class="wr-tag">Mejor partida</span><b>${esc(MAPS(b.map))} ${b.my_score}–${b.enemy_score}</b>
          <span translate="no">rating <b>${dec(b.rating, 2)}</b> · ${b.kills}/${b.deaths} · ${longDate(b.played_at)}</span>
          <button class="btn sm ghost" data-go="match" data-id="${b.id}">Ver partida</button></div>` : ""}
        ${j ? `<div class="wr-best"><span class="wr-tag gold">Mejor jugada</span><b translate="no">${esc(j.big)} ${wL("en", "on")} ${esc(MAPS(j.map))}</b>
          <span>ronda ${j.round} · ${esc(j.tags.join(" · "))}</span>
          <span class="wr-best-btns"><button class="btn sm" data-go="replay">▶ Replay</button><button class="btn sm ghost" data-go="clip">🎬 Clip</button></span></div>` : ""}`]);
    }
    const extra = [];
    if (d.xp) extra.push(`<div><b>${thou(d.xp)}</b><span>XP ganada</span></div>`);
    if (d.weapons?.length) extra.push(`<div><b>${esc(WNAME(d.weapons[0].weapon))}</b><span>tu arma: ${thou(d.weapons[0].k)} bajas con demo</span></div>`);
    if (d.inventory) extra.push(`<div><b class="${d.inventory.end >= d.inventory.start ? "up" : "down"}">${sgn(d.inventory.end - d.inventory.start, 0, v => thou(v) + " €")}</b><span>tu inventario (${thou(d.inventory.end)} €)</span></div>`);
    if (d.faceit) extra.push(`<div><b>${thou(d.faceit.end)}</b><span>elo de FACEIT (máximo ${thou(d.faceit.peak)})</span></div>`);
    if (d.banned_matches) extra.push(`<div><b>${d.banned_matches}</b><span>partida${d.banned_matches > 1 ? "s" : ""} con alguien baneado después</span></div>`);
    if (extra.length) S.push(["extra", `<div class="wr-kicker">Y además</div><div class="wr-tiles">${extra.join("")}</div>`]);
    S.push(["end", `<div class="wr-kicker">Así fue tu ${d.year}</div><canvas id="wrCanvas" class="wr-canvas"></canvas>
      <div class="wr-end-btns"><button class="btn primary" data-go="png">Guardar imagen</button><button class="btn ghost" data-go="montage" title="Un vídeo 2D con tus 8 mejores jugadas del año">🎬 Montaje del año</button>${window.Discord?.ready ? `<button class="btn ghost" data-go="discord">Enviar a Discord</button>` : ""}<button class="btn ghost" data-go="again">Ver otra vez</button></div>`]);
    return S;
  }
  function spark(line) {
    if (!line || line.length < 2) return "";
    const W = 560, H = 120, xs = line.map(p => new Date(p[0]).getTime()), ys = line.map(p => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const X = t => 8 + (W - 16) * (t - x0) / ((x1 - x0) || 1), Y = v => H - 10 - (H - 24) * (v - y0) / ((y1 - y0) || 1);
    const pts = line.map((p, i) => `${X(xs[i]).toFixed(1)},${Y(ys[i]).toFixed(1)}`).join(" ");
    const pk = ys.indexOf(y1);
    return `<svg class="wr-spark" viewBox="0 0 ${W} ${H}" role="img" aria-label="Premier a lo largo del año">
      <polyline points="${pts}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="${X(xs[pk])}" cy="${Y(y1)}" r="5" fill="var(--neon)" stroke="var(--surface)" stroke-width="2"><title>Máximo: ${thou(y1)}</title></circle>
      <circle cx="${X(xs[xs.length - 1])}" cy="${Y(ys[ys.length - 1])}" r="4" fill="var(--text)" stroke="var(--surface)" stroke-width="2"><title>Final: ${thou(ys[ys.length - 1])}</title></circle></svg>`;
  }

  let S = [];
  async function open(year) {
    try { await get(year); } catch { toast("No se pudo preparar tu año"); return; }
    if (!D.ok) { toast("Aún no hay partidas suficientes"); return; }
    S = slides(D); idx = 0;
    let ov = $("#wrOv");
    if (!ov) { ov = document.createElement("div"); ov.id = "wrOv"; ov.className = "wr-ov"; document.body.appendChild(ov); }
    ov.hidden = false;
    document.addEventListener("keydown", onKey);
    show();
  }
  function close() {
    clearTimeout(timer);
    const ov = $("#wrOv"); if (ov) ov.hidden = true;
    document.removeEventListener("keydown", onKey);
  }
  function onKey(e) {
    if (e.key === "Escape") close();
    else if (e.key === "ArrowRight" || e.key === " ") { e.preventDefault(); go(1); }
    else if (e.key === "ArrowLeft") go(-1);
  }
  function go(n) { idx = Math.max(0, Math.min(S.length - 1, idx + n)); show(); }
  function show() {
    clearTimeout(timer);
    const ov = $("#wrOv"), [kind, html] = S[idx];
    ov.innerHTML = `<div class="wr-stage wr-k-${kind}">
      <div class="wr-prog">${S.map((_, i) => `<i class="${i < idx ? "done" : i === idx ? "cur" : ""}"><b style="animation-duration:${SLIDE_MS}ms"></b></i>`).join("")}</div>
      <button class="wr-x" title="Cerrar (Esc)" aria-label="Cerrar">✕</button>
      <div class="wr-slide">${html}</div>
      <button class="wr-nav prev" aria-label="Anterior" ${idx ? "" : "hidden"}>‹</button><button class="wr-nav next" aria-label="Siguiente" ${idx < S.length - 1 ? "" : "hidden"}>›</button>
      <div class="wr-foot">CS2 STATS · ${D.year}</div></div>`;
    ov.querySelector(".wr-x").onclick = close;
    ov.querySelector(".wr-nav.prev").onclick = () => go(-1);
    ov.querySelector(".wr-nav.next").onclick = () => go(1);
    const st = ov.querySelector(".wr-stage");
    st.onmouseenter = () => { paused = true; clearTimeout(timer); st.classList.add("paused"); };
    st.onmouseleave = () => { paused = false; st.classList.remove("paused"); if (idx < S.length - 1) timer = setTimeout(() => go(1), SLIDE_MS / 2); };
    // En el móvil: deslizar a los lados cambia de diapositiva (en vertical se desplaza la diapositiva si no cabe)
    let t0 = null;
    st.ontouchstart = e => { const t = e.touches[0]; t0 = t ? [t.clientX, t.clientY] : null; };
    st.ontouchend = e => {
      const t = e.changedTouches[0]; if (!t0 || !t) return;
      const dx = t.clientX - t0[0], dy = t.clientY - t0[1]; t0 = null;
      if (Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(dy)) go(dx < 0 ? 1 : -1);
    };
    ov.querySelectorAll("[data-go]").forEach(b => b.onclick = () => act(b.dataset.go, b));
    if (kind === "end") drawCard($("#wrCanvas"));
    else if (!paused) timer = setTimeout(() => go(1), SLIDE_MS);
  }
  function act(a, b) {
    const j = D.best_play;
    if (a === "png") savePng();
    else if (a === "again") { idx = 0; show(); }
    else if (a === "match") { close(); openMatch(+b.dataset.id); }
    else if (a === "replay" && j) { close(); window.Replay && Replay.open(j.match_id, j.round, { tick: j.tick, follow: true, play: true }); }
    else if (a === "clip" && j) { close(); goSection("clips-2d"); setTimeout(() => startClipJob([j]), 600); }
    else if (a === "discord" && window.Discord) { const c = document.createElement("canvas"); drawCard(c); Discord.sendCanvas(c, `🏆 Mi ${D.year} en CS2`, `cs2-mi-${D.year}.png`); }
    else if (a === "montage") { close(); autoMontage(String(D.year), "2d", 8); }
  }

  // ---------- Tarjeta PNG (1080×1350, para redes)
  function drawCard(c) {
    const d = D, T = d.totals, W = 1080, H = 1350;
    c.width = W; c.height = H;
    const g = c.getContext("2d"), acc = themeRGB("--acc-rgb"), a2 = themeRGB("--acc2-rgb"), neon = themeRGB("--neon-rgb");
    const rgb = (v, a = 1) => `rgba(${v[0]},${v[1]},${v[2]},${a})`, F = (w, s) => `${w} ${s}px 'Segoe UI', system-ui, sans-serif`;
    const bg = g.createLinearGradient(0, 0, W, H); bg.addColorStop(0, "#0d0817"); bg.addColorStop(1, "#1a0f2e");
    g.fillStyle = bg; g.fillRect(0, 0, W, H);
    [[120, -60, 800, a2, .5], [W, H, 900, neon, .25], [W, 380, 500, acc, .18]].forEach(([x, y, r, col, a]) => {
      const gr = g.createRadialGradient(x, y, 10, x, y, r); gr.addColorStop(0, rgb(col, a)); gr.addColorStop(1, rgb(col, 0)); g.fillStyle = gr; g.fillRect(0, 0, W, H);
    });
    g.strokeStyle = rgb(acc, .9); g.lineWidth = 3; g.shadowColor = rgb(acc, .9); g.shadowBlur = 20; rr(g, 22, 22, W - 44, H - 44, 30); g.stroke(); g.shadowBlur = 0;
    g.font = F(800, 36); g.fillStyle = "#f3eefb"; g.fillText("CS2", 70, 100);
    g.fillStyle = rgb(neon); g.shadowColor = rgb(neon, .9); g.shadowBlur = 16; g.fillText("STATS", 70 + g.measureText("CS2 ").width, 100); g.shadowBlur = 0;
    g.fillStyle = "#c9bedb"; g.font = F(600, 30); g.fillText("Tu año en CS2" + (d.name ? ` · ${d.name}` : ""), 70, 175);
    g.font = F(900, 230); g.fillStyle = "#fff"; g.shadowColor = rgb(neon, .8); g.shadowBlur = 40; g.fillText(String(d.year), 60, 400); g.shadowBlur = 0;
    g.font = F(600, 34); g.fillStyle = "#e8defa";
    g.fillText(`${thou(T.matches)} partidas · ${dec(T.hours, 0)} horas · ${dec(T.winrate, 0)} % ganadas`, 70, 470);
    const tiles = [["Bajas", thou(T.kills)], ["K/D", T.kd != null ? dec(T.kd, 2) : "—"], ["HS", T.hs != null ? dec(T.hs, 0) + " %" : "—"],
      ["ADR", T.adr != null ? dec(T.adr, 0) : "—"], ["ACE", thou(T.aces)], ["4K", thou(T.k4)]];
    tiles.forEach(([l, v], i) => {
      const x = 70 + (i % 3) * 320, y = 530 + Math.floor(i / 3) * 170;
      g.fillStyle = "rgba(255,255,255,.06)"; rr(g, x, y, 296, 146, 20); g.fill(); g.strokeStyle = rgb(acc, .35); g.lineWidth = 1.5; g.stroke();
      g.fillStyle = "#c9bedb"; g.font = F(600, 26); g.fillText(l, x + 26, y + 46);
      g.fillStyle = l === "ACE" ? "#fed700" : "#fff"; g.font = F(800, 62); g.fillText(v, x + 26, y + 118);
    });
    let y = 920;
    const line = (label, value, color) => {
      g.fillStyle = "#8d82a0"; g.font = F(600, 26); g.fillText(label, 70, y);
      g.fillStyle = color || "#fff"; g.font = F(800, 40); g.fillText(value, 70, y + 48); y += 112;
    };
    if (d.premier) line("PREMIER", `${thou(d.premier.start)} → ${thou(d.premier.end)}  (máx. ${thou(d.premier.peak)})`, premierTier(d.premier.end).color);
    if (d.maps.length) line("TU MAPA", `${MAPS(d.maps[0].map)} · ${d.maps[0].n} partidas${d.best_map ? ` · mejor: ${MAPS(d.best_map.map)} ${dec(d.best_map.winrate, 0)} %` : ""}`);
    if (d.best_play) line("MEJOR JUGADA", `${d.best_play.big} en ${MAPS(d.best_play.map)} (ronda ${d.best_play.round})`, "#fed700");
    g.fillStyle = "#8d82a0"; g.font = F(400, 22); g.fillText("Hecho con CS2 STATS · github.com/ferniplayer3d/cs2-stats", 70, H - 64);
  }
  function savePng() { const c = document.createElement("canvas"); drawCard(c); cardDownload(c, `cs2-mi-${D.year}.png`); }

  return { open, loadCard, banner, get data() { return D; } };
})();

// Aviso en Estadísticas (diciembre y enero) y tarjeta si la app se abre directamente en Extras
setTimeout(() => { Wrapped.banner(); if (location.hash === "#extras") Wrapped.loadCard(); }, 1500);
