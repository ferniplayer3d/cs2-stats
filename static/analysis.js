"use strict";
// =====================================================================
// Análisis (post-partida, mejores momentos, granadas), estadísticas nuevas
// (previsión de Premier, mapas y vetos, comparar periodos, compañeros),
// aviso de descanso, tarjetas PNG, historial del inventario y búsqueda Ctrl+K.
// Usa las utilidades de app.js ($, api, esc, fmt, MAPS, date, qs, toast…).
// =====================================================================
const thou = v => (v < 0 ? "-" : "") + Math.round(Math.abs(v)).toLocaleString(window.NUMLOC || "es-ES", { useGrouping: "always" });
const dec = (v, d = 1) => v == null || Number.isNaN(v) ? "—" : Number(v).toLocaleString(window.NUMLOC || "es-ES", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: false });
const sgn = (v, d = 0, f = x => dec(x, d)) => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "±") + f(Math.abs(v));
const shortDate = s => s ? new Date(s).toLocaleDateString("es-ES", { day: "numeric", month: "short" }) : "—";
const resWord = r => ({ W: "Victoria", L: "Derrota", T: "Empate" }[r] || "");
const postJSON = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());

// Ir a una sección (de cualquier pestaña): cambia de pestaña, la despliega y la centra
function goSection(key) {
  const d = document.querySelector(`details.fold[data-key="${key}"]`); if (!d) return;
  const view = Object.entries(VIEWS).find(([, sel]) => d.closest(sel))?.[0] || "stats";
  const hash = { stats: "", extras: "#extras", analysis: "#analisis", replay: "#replay", lineups: "#lineups", binds: "#binds", clips: "#clips", news: "#noticias" }[view];
  const go = () => {
    if (!d.open) animateDetails(d, true);
    d.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
    d.classList.remove("flash-sec"); void d.offsetWidth; d.classList.add("flash-sec");
  };
  if ((location.hash || "") !== hash && !(view === "stats" && location.hash === "#")) { location.hash = hash || "#"; setTimeout(go, 220); }
  else go();
}

// ============================================================ Menú lateral: apartados de Análisis
document.querySelectorAll(".side-sub a[data-sub]").forEach(a => a.addEventListener("click", e => {
  e.preventDefault();
  goSection(a.dataset.sub);
}));
// El apartado a la vista se marca en su submenú (Análisis y Clips)
const anObserver = new IntersectionObserver(es => {
  es.forEach(e => {
    if (!e.isIntersecting) return;
    const link = document.querySelector(`.side-sub a[data-sub="${e.target.dataset.key}"]`);
    link?.parentElement.querySelectorAll("a").forEach(a => a.classList.toggle("cur", a === link));
  });
}, { rootMargin: "-40% 0px -55% 0px" });
["an-post", "an-momentos", "an-buscador", "an-errores", "an-plan", "an-economia", "an-granadas", "an-nivel", "an-mira", "an-impactos", "an-ventaja", "an-roles", "an-estilo", "clips-2d", "clips-3d", "bd-teclas", "bd-miras"].forEach(k => anObserver.observe(document.querySelector(`[data-key="${k}"]`)));

// ============================================================ ANÁLISIS
let postId = null;
function loadAnalysis() {
  analysisDirty = false; loadPostmatch(); loadMoments(); loadGrenades();
  if (typeof loadBuscador === "function") loadBuscador();   // buscador.js
  if (typeof loadStyle === "function") loadStyle();         // estilo.js
  if (typeof loadCoach === "function") loadCoach();   // coach.js: errores, plan y economía
  if (typeof loadLevel === "function") { loadLevel(); loadAdvantage(); loadRoles(); }   // nivel.js (se carga después)
}
function openPostmatch(id) { postId = id; analysisDirty = true; goSection("an-post"); loadPostmatch(); }

// ---------- Post-partida ----------
async function loadPostmatch() {
  const box = $("#anPost");
  let r;
  try { r = await api("/api/analysis/postmatch" + (postId ? "?id=" + postId : "")); } catch { box.innerHTML = `<div class="empty">No se pudo preparar el informe.</div>`; return; }
  if (!r.ok) { box.innerHTML = `<div class="empty">Necesitas al menos una partida con demo. La app las descarga sola al cerrar CS2.</div>`; return; }
  const m = r.match, rw = m.result === "W" ? "up" : m.result === "L" ? "down" : "";
  $("#anPostTag").textContent = `${r.matches.length} partidas con demo`;
  const tiles = r.compare.map(c => {
    const better = c.delta == null ? null : c.delta > 0;
    const rel = c.delta != null && c.avg ? Math.abs(c.delta / c.avg) : 0;
    return `<div class="kpi pm-k"><div class="l">${c.label}</div><div class="v">${c.key === "rating" ? ratingNum(c.value) : dec(c.value, c.dec)}</div>
      <div class="s">${c.avg != null ? `media ${dec(c.avg, c.dec)} · <span class="${rel < 0.03 ? "muted" : better ? "up" : "down"}">${c.delta > 0 ? "▲" : "▼"} ${dec(Math.abs(c.delta), c.dec)}</span>` : "sin media"}</div></div>`;
  }).join("");
  const tl = r.timeline.map((x, i) => {
    const sideCh = i > 0 && x.side && r.timeline[i - 1].side && x.side !== r.timeline[i - 1].side;
    return `<div class="pm-r ${x.won ? "W" : "L"}${sideCh ? " half" : ""}" title="Ronda ${x.n} · ${x.side || "?"} · ${x.won ? "ganada" : "perdida"} · ${x.kills} bajas tuyas${x.damage != null ? " · " + x.damage + " de daño" : ""}${x.died ? " · moriste" : ""}"><b>${x.kills || ""}</b><i>${x.died ? "✝" : ""}</i></div>`;
  }).join("");
  const a = r.aim || {}, av = r.aim_avg || {};
  const aimRow = (k, l, suf, lowGood) => a[k] == null ? "" : `<div class="pm-aim"><span>${l}</span><b>${dec(a[k], 0)}${suf}</b>${av[k] != null ? `<small class="${Math.abs(a[k] - av[k]) < 2 ? "muted" : (a[k] > av[k]) !== !!lowGood ? "up" : "down"}">media ${dec(av[k], 0)}${suf}</small>` : ""}</div>`;
  box.innerHTML = `
    <div class="pm-head">
      <div><div class="pm-title">${esc(MAPS(m.map))} · <span class="${rw}">${m.my_score}–${m.enemy_score} ${resWord(m.result)}</span></div>
        <div class="muted">${date(m.played_at)} · ${esc(MODES[m.mode] || m.mode || "")}${m.premier_new ? ` · Premier ${thou(m.premier_new)}${m.premier_old ? ` (<span class="${m.premier_new >= m.premier_old ? "up" : "down"}">${sgn(m.premier_new - m.premier_old, 0, thou)}</span>)` : ""}` : ""}</div></div>
      <div class="pm-tools">
        <label>Partida <select id="pmPick">${r.matches.map(x => `<option value="${x.id}"${x.id === m.id ? " selected" : ""}>${shortDate(x.played_at)} · ${esc(MAPS(x.map))} ${x.my_score}–${x.enemy_score}</option>`).join("")}</select></label>
        <button class="btn" id="pmCard">Tarjeta PNG</button>${window.Discord ? Discord.button("pmDc") : ""}
        <button class="btn primary" id="pmReplay">Ver en Replay</button>
      </div>
    </div>
    ${r.report?.verdict ? pmVerdict(r.report) : ""}
    <div class="kpis pm-kpis">${tiles}</div>
    <p class="aim-note" style="margin-top:6px">Comparado con tu media de las ${r.avg_n} partidas anteriores.</p>
    ${r.report ? pmReport(r.report, m.id, m.map) : `
    <div class="pm-cols">
      <div class="pm-col good"><h3>Lo mejor</h3>${r.good.length ? `<ul>${r.good.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : `<p class="muted">Partida discreta: nada destacó por encima de tu nivel.</p>`}</div>
      <div class="pm-col bad"><h3>A mejorar</h3>${r.bad.length ? `<ol>${r.bad.map(t => `<li>${esc(t)}</li>`).join("")}</ol>` : `<p class="muted">Nada grave que corregir. ¡Bien jugado!</p>`}</div>
    </div>`}
    <h3 class="sess-h">Ronda a ronda <small>número = tus bajas · ✝ = moriste · la línea marca el cambio de lado</small></h3>
    <div class="pm-rounds">${tl}</div>
    ${r.winprob ? `<div id="pmWin"></div>` : ""}
    ${r.report ? pmBoard(r.report) : ""}
    <div class="pm-bottom${r.report ? " solo" : ""}">${r.report ? "" : `
      <div><h3 class="sess-h">Puntería <small>esta partida frente a tu media</small></h3>
        ${aimRow("sacc", "Con el rival a la vista", " %")}${aimRow("first_acc", "Primera bala", " %")}${aimRow("still", "Disparando quieto", " %")}${aimRow("hs_hits", "Impactos a la cabeza", " %")}${aimRow("ttd", "Tiempo hasta el daño", " ms", true)}
        ${r.utility ? `<div class="pm-aim"><span>Granadas lanzadas</span><b>${r.utility.thrown}</b><small class="muted">${r.utility.enemies_blinded} rivales cegados</small></div>` : ""}</div>`}
      <div><h3 class="sess-h">Momentos de la partida</h3>${r.moments.length ? r.moments.map(momentCard).join("") : `<p class="muted">Ninguna ronda de 3 o más bajas ni clutch esta vez.</p>`}</div>
    </div>`;
  if (r.winprob) renderWinProb($("#pmWin"), r.winprob, m.id);
  $("#pmPick").onchange = e => { postId = +e.target.value; loadPostmatch(); };
  $("#pmReplay").onclick = () => window.Replay && Replay.open(m.id, 1);
  $("#pmCard").onclick = async () => exportMatchCard(await api("/api/match/" + m.id));
  const pd = $("#pmDc"); if (pd) pd.onclick = async () => cardToDiscord(`🎮 ${MAPS(m.map)} ${m.my_score}–${m.enemy_score}`, exportMatchCard, await api("/api/match/" + m.id));
  bindMomentButtons(box);
  box.querySelectorAll(".pm-chip").forEach(b => b.onclick = () => window.Replay &&
    Replay.open(m.id, +b.dataset.r, b.dataset.t ? { tick: +b.dataset.t, follow: true, play: true } : { follow: true }));
  box.querySelectorAll(".pm-focus a[data-go]").forEach(a => a.onclick = e => { e.preventDefault(); location.hash = a.dataset.go; });
  enhanceAllSelects(box);
}

// ---------- Informe al estilo de Leetify / Scope.gg / Refrag / HLTV (cs2stats/informe.py) ----------
const pmFmt = (mt, v) => v == null ? "—" : mt.key === "rating" ? dec(v, 2) : dec(v, mt.dec) + mt.suf;
const pmTone = p => p == null ? "" : p >= 65 ? "up" : p <= 35 ? "down" : "";
function pmVerdict(rep) {
  const v = rep.verdict, cls = v.rating >= 1.3 ? "elite" : v.rating >= 1.1 ? "good" : v.rating >= 0.95 ? "mid" : "low";
  const d = v.delta == null || Math.abs(v.delta) < 0.05 ? "" : ` (<span class="${v.delta > 0 ? "up" : "down"}">${sgn(v.delta, 2)}</span>)`;
  return `<div class="pm-verdict ${cls}"><div class="pm-v-rank"><b>${v.rank}.º</b><small>de ${v.n}</small></div>
    <div><div class="pm-v-tier">${esc(v.tier)}</div>
      <p><span>Rating</span> ${ratingNum(v.rating)} · <span>${v.rank}.º de ${v.n} en la partida</span>${v.avg != null ? ` · <span>tu media es ${dec(v.avg, 2)}</span>${d}` : ""}</p>
      ${v.best ? `<p><span>Lo mejor:</span> <b>${esc(v.best.name)}</b> <span>(mejor que el ${v.best.score} % de los jugadores de tu nivel)</span></p>` : ""}
      ${v.worst ? `<p><span>Lo que más te costó:</span> <b>${esc(v.worst.name)}</b> <span>(solo mejor que el ${v.worst.score} %)</span></p>` : ""}</div></div>`;
}
function pmReport(rep, mid, map) {
  const ref = rep.ref || {};
  const cats = rep.cats.map(c => {
    const rows = c.metrics.map(mt => {
      const z = mt.avg == null || mt.value == null ? null : (mt.higher ? mt.value - mt.avg : mt.avg - mt.value);
      const rel = z == null || !mt.avg ? 0 : Math.abs(z / mt.avg);
      return `<div class="pm-m" title="${esc(mt.expl)}">
        <span>${esc(mt.label)}</span>
        <b class="${pmTone(mt.pct)}">${pmFmt(mt, mt.value)}</b>
        <small class="${z == null || rel < 0.04 ? "muted" : z > 0 ? "up" : "down"}">${mt.avg != null ? `media ${pmFmt(mt, mt.avg)}` : ""}</small>
        <small class="muted">${mt.value != null && mt.lobby_rank ? `${mt.lobby_rank}.º/${mt.lobby_n}` : ""}</small></div>`;
    }).join("");
    return `<div class="pm-cat"><div class="pm-cat-h"><b>${esc(c.name)}</b>${c.score != null ? `<span class="${pmTone(c.score)}">${c.score}</span>` : `<span class="muted">—</span>`}</div>
      <div class="pm-bar" title="${c.score != null ? `Mejor que el ${c.score} % de los jugadores de tu nivel` : "Sin datos suficientes"}"><i style="width:${c.score ?? 0}%" class="${pmTone(c.score)}"></i></div>
      ${rows}</div>`;
  }).join("");
  const item = (x, bad) => `<li><b>${esc(x.title)}</b> <span>${esc(x.text)}</span>${x.ref ? ` <small class="pm-ref">(<span>${esc(x.ref)}</span>)</small>` : ""}
    ${x.tip ? `<div class="pm-tip"><b>Consejo:</b> <span>${esc(x.tip)}</span></div>` : ""}
    ${x.rounds?.length ? `<div class="pm-chips">${x.rounds.map(rr => `<button class="pm-chip" data-r="${rr.n}" data-t="${rr.t ?? ""}" title="Ver la ronda ${rr.n} en la Replay">R${rr.n} ▶</button>`).join("")}</div>` : ""}</li>`;
  const f = rep.focus;
  return `
    <h3 class="sess-h">Tu partida por áreas <small>${ref.band ? `número = mejor que ese % de jugadores de tu nivel (Premier ${esc(ref.band)}) · «media» = tu media · «3.º/10» = puesto en esta partida`
      : "número = mejor que ese % de jugadores de tus partidas · «media» = tu media · «3.º/10» = puesto en esta partida"}</small></h3>
    <div class="pm-cats">${cats}</div>
    <div class="pm-cols">
      <div class="pm-col good"><h3>Lo mejor</h3>${rep.good.length ? `<ul>${rep.good.map(x => item(x)).join("")}</ul>` : `<p class="muted">Partida discreta: nada destacó por encima de tu media ni de tu nivel.</p>`}</div>
      <div class="pm-col bad"><h3>A mejorar</h3>${rep.bad.length ? `<ol>${rep.bad.map(x => item(x, true)).join("")}</ol>` : `<p class="muted">Nada fue peor que tu media y que tu nivel. ¡Bien jugado!</p>`}</div>
    </div>
    ${f ? `<div class="pm-focus"><div class="l"><span>Para la próxima partida ·</span> <span>${esc(f.cat)}</span></div><p>${esc(f.text)}</p>
      ${f.key === "granadas" ? `<a href="#lineups" data-go="#lineups" class="btn sm">Lineups de ${esc(MAPS(map))}</a>` : ""}</div>` : ""}
    <p class="aim-note">${ref.band ? `Referencias: tu media de ${ref.hist} partidas, los ${ref.lobby} jugadores de esta partida y ${thou(ref.pool || 0)} actuaciones de jugadores de tu nivel. Los consejos solo salen cuando algo va peor que tu media y que tu nivel.`
      : `Referencias: tu media de ${ref.hist} partidas, los ${ref.lobby} jugadores de esta partida y ${thou(ref.pool || 0)} actuaciones de todos los jugadores de tus demos. Los consejos solo salen cuando algo va peor que tu media y que tu nivel.`}</p>`;
}
function pmBoard(rep) {
  const row = p => `<tr class="${p.me ? "me" : ""}"><td>${esc(p.name || "?")}${p.premier ? ` <small class="muted">${thou(p.premier)}</small>` : ""}</td>
    <td class="n">${p.k ?? "—"}</td><td class="n">${p.d ?? "—"}</td><td class="n">${p.a ?? "—"}</td>
    <td class="n">${dec(p.adr, 0)}</td><td class="n">${p.kast != null ? dec(p.kast, 0) + " %" : "—"}</td>
    <td class="n"${p.rating_t != null || p.rating_ct != null ? ` title="Rating en sus rondas de T: ${dec(p.rating_t, 2)} · de CT: ${dec(p.rating_ct, 2)}"` : ""}>${ratingNum(p.rating)}</td><td class="n ${p.swing >= 0 ? "up" : "down"}">${p.swing != null ? pctS(p.swing) : "—"}</td>
    <td class="n">${p.ow}–${p.ol}</td><td class="n">${p.tk}</td><td class="n">${p.fl}</td><td class="n">${p.ud}</td><td class="n">${p.clutch || ""}</td></tr>`;
  const head = t => `<tr class="pm-team"><th colspan="13">${t}</th></tr>`;
  const mine = rep.board.filter(p => p.team), them = rep.board.filter(p => !p.team);
  return `<h3 class="sess-h">Marcador ampliado <small>como en HLTV y Leetify: duelos iniciales, bajas devueltas, rivales cegados (más de 1,1 s) y daño de granadas</small></h3>
    <div class="table-wrap"><table class="pm-board"><thead><tr><th>Jugador</th><th class="n">K</th><th class="n">D</th><th class="n">A</th><th class="n">ADR</th><th class="n">KAST</th>
      <th class="n">Rating</th><th class="n" title="Round swing por ronda">Swing</th><th class="n" title="Duelos iniciales ganados–perdidos">1.er duelo</th>
      <th class="n" title="Bajas de compañeros devueltas en 5 s">Cambios</th><th class="n" title="Rivales cegados más de 1,1 s">Cegados</th>
      <th class="n" title="Daño de HE y molotov">Daño gr.</th><th class="n" title="Clutches ganados / jugados">Clutch</th></tr></thead>
      <tbody>${head("Tu equipo")}${mine.map(row).join("")}${head("Rivales")}${them.map(row).join("")}</tbody></table></div>`;
}

// ---------- Probabilidad de victoria (modelo de cs2stats/winprob.py) ----------
const WP_PARTS = [["kill", "Kills", "ajustadas por economía: matar a alguien mucho peor equipado cuenta menos, y a alguien mejor equipado, más"],
  ["dmg", "Daño", "ADR"], ["surv", "Supervivencia", "rondas que acabas vivo; morir contra alguien mucho mejor equipado cuenta menos"],
  ["kast", "KAST", "rondas con kill, asistencia (más de 40 de daño o un cegado), supervivencia o intercambio"],
  ["multi", "Multikills", "rondas con 2 o más bajas"],
  ["swing", "Round swing", "cuánto mueven tus acciones la probabilidad de ganar la ronda; el mérito se reparte con quien asiste y con el compañero al que vengas, y las bajas con la bomba ya imposible de desactivar no cuentan"]];
const pctS = v => (v > 0 ? "+" : v < 0 ? "−" : "") + dec(Math.abs(v), 1) + " %";
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function wpEventText(e) {
  if (e.k === "kill") return `${esc(e.a || "El mundo")} → ${esc(e.v || "?")}${e.w ? " " + wIcon(e.w) : ""}`;
  return { plant: `Bomba plantada${e.a ? " por " + esc(e.a) : ""}`, defuse: `Bomba desactivada${e.a ? " por " + esc(e.a) : ""}`, explode: "La bomba explota",
    nodefuse: "Ya no da tiempo a desactivar la bomba" }[e.k] || esc(e.k);
}
function renderWinProb(el, w, mid) {
  let sel = w.rounds.reduce((b, r) => Math.abs(r.my_swing) > Math.abs(b.my_swing) ? r : b, w.rounds[0])?.n;
  const maxSw = Math.max(10, ...w.rounds.map(r => Math.abs(r.my_swing)));
  const parts = w.parts ? WP_PARTS.map(([k, l, t]) => {
    const v = w.parts[k], pc = Math.min(100, v / 2 * 100);
    return `<div class="wp-part" title="${esc(t)}"><span>${l}</span><i><b style="width:${pc}%" class="${v >= 1.05 ? "up" : v <= .95 ? "down" : ""}"></b><em></em></i><small>${dec(v, 2)}</small></div>`;
  }).join("") : "";
  const strip = w.rounds.map((r, i) => {
    const h = Math.round(Math.min(1, Math.abs(r.my_swing) / maxSw) * 26), half = i > 0 && r.side && w.rounds[i - 1].side && r.side !== w.rounds[i - 1].side;
    return `<button class="wp-r ${r.won ? "W" : r.won === false ? "L" : ""}${half ? " half" : ""}" data-n="${r.n}" title="Ronda ${r.n} · ${r.won ? "ganada" : "perdida"} · tu swing ${pctS(r.my_swing)} · al empezar ${dec(r.p0, 0)} %">
      <span class="wp-bar ${r.my_swing >= 0 ? "pos" : "neg"}" style="height:${h}px"></span><small>${r.n}</small></button>`;
  }).join("");
  el.innerHTML = `
    <h3 class="sess-h">Probabilidad de victoria <small>en cada momento de la ronda, según quién sigue vivo, el equipo de cada uno y la bomba · modelo ajustado con las rondas de tus demos</small></h3>
    <div class="wp-top">
      <div class="wp-rating"><div class="l">Rating 3.0</div><div class="v">${ratingNum(w.rating)}</div>
        ${w.rating != null ? `<div class="s">${ratingTier(w.rating)[2]}</div>` : ""}
        ${w.rating_t != null || w.rating_ct != null ? `<div class="s">Por lado: T <b>${w.rating_t != null ? dec(w.rating_t, 2) : "—"}</b> · CT <b>${w.rating_ct != null ? dec(w.rating_ct, 2) : "—"}</b></div>` : ""}
        <div class="s">Round swing: <b class="${w.swing >= 0 ? "up" : "down"}">${pctS(w.swing)}</b> por ronda</div>
        <div class="wp-parts">${parts}</div>
        <p class="aim-note">1,00 = jugador medio de tus partidas. HLTV no publica su fórmula: este usa las mismas piezas. En una sola partida la nota varía mucho (un par de clutches la mueven): fíate más de la media de muchas.</p></div>
      <div class="wp-main">
        <div class="wp-strip" role="tablist" aria-label="Rondas">${strip}</div>
        <div class="wp-chart"></div>
      </div>
    </div>
    ${w.moments.length ? `<h3 class="sess-h">Tus jugadas que más cambiaron la ronda</h3><div class="wp-moments">${w.moments.map(x => `
      <div class="wp-mom"><b class="${x.d >= 0 ? "up" : "down"}">${pctS(x.d)}</b><span>Ronda ${x.round} · ${clock(x.s)} · ${wpEventText(x)}</span>
        <button class="btn sm mom-go" data-mid="${mid}" data-r="${x.round}" data-t="${x.tick - 4 * 64}" title="Verlo en la Replay">▶</button></div>`).join("")}</div>` : ""}
    ${w.upsets.length || w.throws.length ? `<p class="muted wp-note">${w.upsets.length ? `Remontadas (ganadas con un 15 % o menos en algún momento): rondas ${w.upsets.join(", ")}. ` : ""}${w.throws.length ? `Se escaparon (perdidas con un 85 % o más en algún momento): rondas ${w.throws.join(", ")}.` : ""}</p>` : ""}`;
  const draw = () => {
    const r = w.rounds.find(x => x.n === sel); if (!r) return;
    el.querySelectorAll(".wp-r").forEach(b => { b.classList.toggle("cur", +b.dataset.n === sel); b.setAttribute("aria-selected", String(+b.dataset.n === sel)); });
    const W = 640, H = 190, L = 34, R = 10, T = 10, B = 22, dur = Math.max(r.dur, ...r.points.map(p => p.s), 10);
    const X = s => L + (W - L - R) * s / dur, Y = p => T + (H - T - B) * (1 - p / 100);
    let d = `M${X(0)},${Y(r.points[0].p)}`;
    r.points.slice(1).forEach(p => { d += `H${X(p.s)}V${Y(p.p)}`; });
    d += `H${X(dur)}`;
    const dots = r.points.slice(1).map(p => {
      const col = p.k === "kill" ? (p.mine ? "var(--good)" : "var(--bad)") : "var(--neon)";
      return `<circle cx="${X(p.s)}" cy="${Y(p.p)}" r="${p.me ? 6 : 3.5}" fill="${col}" ${p.me ? `stroke="#fff" stroke-width="2"` : ""}><title>${clock(p.s)} · ${p.k === "kill" ? `${p.a || "?"} mata a ${p.v || "?"}` : p.k === "plant" ? "Bomba plantada" : p.k === "defuse" ? "Bomba desactivada" : p.k === "nodefuse" ? "Ya no da tiempo a desactivar la bomba" : "Explota"} · ${dec(p.p, 0)} %${p.d ? ` · tú ${pctS(p.d)}` : ""}</title></circle>`;
    }).join("");
    const ticks = [];
    for (let s = 0; s <= dur; s += 15) ticks.push(`<text x="${X(s)}" y="${H - 6}" text-anchor="middle">${clock(s)}</text>`);
    el.querySelector(".wp-chart").innerHTML = `
      <div class="wp-ch-h"><b>Ronda ${r.n}</b> <span class="muted">${r.side || ""} · ${r.won ? "ganada" : "perdida"} · al empezar ${dec(r.p0, 0)} %${r.eq ? ` (equipo medio ${thou(r.eq.mine)} $ contra ${thou(r.eq.enemy)} $)` : ""} · tu swing <b class="${r.my_swing >= 0 ? "up" : "down"}">${pctS(r.my_swing)}</b></span></div>
      <svg viewBox="0 0 ${W} ${H}" class="wp-svg" role="img" aria-label="Probabilidad de que gane tu equipo durante la ronda ${r.n}">
        ${[0, 50, 100].map(v => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="${v === 50 ? "mid" : ""}"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v} %</text>`).join("")}
        ${ticks.join("")}
        <path d="${d}" class="ln"/>${dots}
      </svg>
      <ol class="wp-evs">${r.points.slice(1).map(p => `<li class="${p.me ? "me" : ""}"><span class="muted">${clock(p.s)}</span> ${wpEventText(p)} <b>${dec(p.p, 0)} %</b>${p.d ? ` <small class="${p.d >= 0 ? "up" : "down"}">tú ${pctS(p.d)}</small>` : ""}</li>`).join("") || `<li class="muted">Sin bajas: la ronda se decidió por tiempo.</li>`}</ol>`;
  };
  el.querySelectorAll(".wp-r").forEach(b => b.onclick = () => { sel = +b.dataset.n; draw(); });
  draw();
}

// ---------- Mejores momentos ----------
const MOM_KIND = { ace: "ACE", "4k": "4K", "3k": "3K", clutch: "Clutch", dmg: "Daño", fast: "Rápidas", hs: "Solo cabeza" };
let momData = null, momFilter = "all", momSort = "best", momShow = 12;
async function loadMoments() {
  try { momData = await api("/api/analysis/highlights?" + qs()); } catch { $("#anMoments").innerHTML = `<div class="empty">No se pudieron cargar.</div>`; return; }
  $("#anMomTag").textContent = `${momData.items.length} momentos en ${momData.matches} partidas`;
  renderMoments();
}
function momentCard(h) {
  const big = h.kinds.includes("ace") ? "ACE" : h.kinds.includes("4k") ? "4K" : h.kinds.includes("clutch") ? h.tags.find(t => t.startsWith("1v")).split(" ")[0] : h.kinds.includes("3k") ? "3K" : `${h.damage}`;
  return `<div class="mom ${h.type}">
    <div class="mom-big">${esc(big)}${/^\d+$/.test(big) ? "<small>daño</small>" : ""}</div>
    <div class="mom-body">
      <div class="mom-t">${esc(MAPS(h.map))} · ronda ${h.round} <span class="side-${h.side}">${h.side || ""}</span></div>
      <div class="mom-tags">${h.tags.map(t => `<span class="chip imp">${esc(t)}</span>`).join("")}</div>
      <div class="mom-w">${h.weapons.map(w => wIcon(w)).join("")}<span class="muted">${shortDate(h.played_at)} · ${h.score_line} ${resWord(h.result).toLowerCase()}</span></div>
    </div>
    <button class="btn mom-go" data-mid="${h.match_id}" data-r="${h.round}" data-t="${h.tick}" title="Abrir esta ronda en la Replay, siguiendo a tu jugador">▶ Replay</button>
  </div>`;
}
function bindMomentButtons(root) {
  root.querySelectorAll(".mom-go").forEach(b => b.onclick = () => window.Replay &&
    Replay.open(+b.dataset.mid, +b.dataset.r, { tick: +b.dataset.t, follow: true, play: true }));
}
function renderMoments() {
  const box = $("#anMoments"), d = momData;
  if (!d.items.length) { box.innerHTML = `<div class="empty">Aún no hay momentos destacados en tus demos con estos filtros (3 o más bajas, clutch o mucho daño en una ronda).</div>`; return; }
  let items = d.items.filter(h => momFilter === "all" || h.kinds.includes(momFilter));
  if (momSort === "recent") items = [...items].sort((a, b) => (b.played_at || "").localeCompare(a.played_at || "") || a.round - b.round);
  const chips = [["all", "Todos", d.items.length], ...Object.entries(MOM_KIND).filter(([k]) => d.counts[k]).map(([k, l]) => [k, l, d.counts[k]])];
  box.innerHTML = `
    <div class="mom-bar">
      <div class="seg" id="momSeg">${chips.map(([k, l, n]) => `<button data-k="${k}"${k === momFilter ? ' class="on"' : ""}>${l} <small>${n}</small></button>`).join("")}</div>
      <div class="seg" id="momSort"><button data-s="best"${momSort === "best" ? ' class="on"' : ""}>Mejores</button><button data-s="recent"${momSort === "recent" ? ' class="on"' : ""}>Recientes</button></div>
    </div>
    <div class="mom-grid">${items.slice(0, momShow).map(momentCard).join("")}</div>
    ${items.length > momShow ? `<button class="linkbtn" id="momMore" style="margin-top:10px">Ver ${Math.min(12, items.length - momShow)} más (${items.length - momShow} restantes)</button>` : ""}
    <p class="aim-note">Cuentan las rondas con 3 o más bajas, los clutch ganados y las de 300 o más de daño. «▶ Replay» abre la ronda unos segundos antes de la primera baja y sigue a tu jugador. <button class="linkbtn" id="momFind">Buscar cualquier jugada →</button></p>`;
  $("#momFind").onclick = () => openBuscador({ tipo: momFilter === "clutch" ? "clutch" : momFilter === "ace" ? "ace" : momFilter === "4k" ? "4k" : "" });
  $("#momSeg").onclick = e => { const b = e.target.closest("button"); if (b) { momFilter = b.dataset.k; momShow = 12; renderMoments(); } };
  $("#momSort").onclick = e => { const b = e.target.closest("button"); if (b) { momSort = b.dataset.s; renderMoments(); } };
  const more = $("#momMore"); if (more) more.onclick = () => { momShow += 12; renderMoments(); };
  bindMomentButtons(box);
}

// ---------- Granadas ----------
async function loadGrenades() {
  const box = $("#anGren");
  let g;
  try { g = await api("/api/analysis/grenades?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudo calcular.</div>`; return; }
  if (!g.matches) { box.innerHTML = `<div class="empty">Necesitas partidas con demo para analizar tus granadas.</div>`; return; }
  $("#anGrenTag").textContent = `${g.matches} partidas con demo · por partida`;
  const me = g.me, ot = g.others;
  const rows = [
    ["Granadas lanzadas", "total", 1], ["Humos", "smoke", 1], ["Flashes", "flash", 1], ["Rivales cegados", "enemies_blinded", 1],
    ["Rivales por flash", "per_flash", 2], ["Flashes que ciegan a alguien", "useful_pct", 0, " %"], ["Segundos de ceguera causados", "blind_s", 1, " s"],
    ["Compañeros cegados", "team_blinded", 1, "", true], ["Granadas HE", "he", 1], ["Daño por HE", "he_avg", 1],
    ["Molotov / incendiarias", "molotov", 1], ["Daño por molotov", "molo_avg", 1], ["Daño total con granadas", "util_dmg", 0],
  ];
  const tr = ([l, k, d, suf = "", lowGood]) => {
    const a = me[k], b = ot[k];
    if (a == null && b == null) return "";
    const mx = Math.max(a || 0, b || 0) || 1, better = a == null || b == null || Math.abs(a - b) / (b || 1) < 0.06 ? "" : (a > b) !== !!lowGood ? "up" : "down";
    return `<tr><td>${l}</td><td class="n"><b class="${better}">${dec(a, d)}${suf}</b></td><td class="gr-bars"><i class="me" style="width:${(100 * (a || 0) / mx).toFixed(1)}%"></i><i class="ot" style="width:${(100 * (b || 0) / mx).toFixed(1)}%"></i></td><td class="n muted">${dec(b, d)}${suf}</td></tr>`;
  };
  const side = s => g.sides[s] ? `<div class="kpi"><div class="l">Como ${s}</div><div class="v" style="font-size:calc(18px * var(--fs))">${["smoke", "flash", "he", "molotov"].map(k => `${Math.round(g.sides[s][k] || 0)} ${{ smoke: "humos", flash: "flashes", he: "HE", molotov: "molotov" }[k]}`).join(" · ")}</div><div class="s">${Math.round(g.sides[s].en || 0)} rivales cegados en total</div></div>` : "";
  box.innerHTML = `
    <div class="gr-tips">${g.tips.map(t => `<div class="gr-tip">${esc(t)}</div>`).join("")}</div>
    <div class="table-wrap"><table class="gr-t"><thead><tr><th>Por partida</th><th class="n">Tú</th><th><span class="lg-me">Tú</span> frente a <span class="lg-ot">el resto</span></th><th class="n">Resto de jugadores</th></tr></thead><tbody>${rows.map(tr).join("")}</tbody></table></div>
    <div class="kpis gr-sides">${side("T")}${side("CT")}</div>
    <h3 class="sess-h">Partida a partida</h3>
    <div class="table-wrap"><table><thead><tr><th>Fecha</th><th>Mapa</th><th class="n">Humos</th><th class="n">Flashes</th><th class="n">Cegados</th><th class="n">Compañeros</th><th class="n">HE</th><th class="n">Daño HE</th><th class="n">Molotov</th><th class="n">Daño molotov</th></tr></thead><tbody>
      ${g.per_match.map(x => `<tr class="click" data-id="${x.id}"><td>${shortDate(x.played_at)}</td><td>${esc(MAPS(x.map))} <span class="res ${x.result}">${resLabel(x.result)}</span></td><td class="n">${x.smoke || 0}</td><td class="n">${x.flash || 0}</td><td class="n">${x.en || 0}</td><td class="n ${(x.tm || 0) >= 3 ? "down" : ""}">${x.tm || 0}</td><td class="n">${x.he || 0}</td><td class="n">${Math.round(x.he_dmg || 0)}</td><td class="n">${x.molotov || 0}</td><td class="n">${Math.round(x.molotov_dmg || 0)}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="aim-note">«Resto de jugadores» es la media de los otros 9 jugadores de tus mismas partidas (compañeros y rivales). Una flash cuenta si ciega al menos 1 segundo. Pulsa una partida para ver su informe.</p>`;
  box.querySelectorAll("tr[data-id]").forEach(tr => tr.onclick = () => openPostmatch(+tr.dataset.id));
}

// ============================================================ ESTADÍSTICAS NUEVAS
function loadStatsNew() { loadForecast(); loadVeto(); loadMates(); initCompare(); loadTilt(); }

// ---------- Previsión de Premier ----------
async function loadForecast() {
  const box = $("#forecast");
  let f;
  try { f = await api("/api/stats/forecast"); } catch { return; }
  if (!f.ok) { box.innerHTML = `<div class="empty">Hacen falta al menos 6 partidas de Premier con puntuación.</div>`; return; }
  const tier = premierTier(f.current), nt = premierTier(f.next_tier), fl = premierTier(f.floor);
  const tile = (l, v, s, cls = "", tip = "") => `<div class="kpi"${tip ? ` title="${esc(tip)}"` : ""}><div class="l">${l}</div><div class="v ${cls}">${v}</div><div class="s">${s}</div></div>`;
  const bt = f.backtest;
  const risk = f.p_drop10 != null && f.p_drop10 >= 5;
  box.innerHTML = `<div class="kpis fc-kpis">
      ${tile("Ahora", `<span style="color:${tier.color}">${thou(f.current)}</span>`, f.best_all > f.best ? `mejor de la temporada: ${thou(f.best)} · récord: ${thou(f.best_all)}` : `mejor de la temporada: ${thou(f.best)}`)}
      ${tile("Forma", `${f.w30}/${f.n30}`, `victorias en tus últimas ${f.n30} · cada una +${thou(f.gain)}, cada derrota −${thou(f.loss)}`, f.w30 * 2 >= f.n30 ? "up" : "down",
        `De media en tus últimas ${f.n_gain} victorias y ${f.n_loss} derrotas con la puntuación de antes y de después. Probabilidad de ganar estimada: ${dec(f.p, 0)} % (para no subir ni bajar haría falta un ${dec(f.p_eq, 0)} %).`)}
      ${tile("En 10 partidas", `~${thou(f.in10)}`, `8 de cada 10 veces, entre ${thou(f.in10_lo)} y ${thou(f.in10_hi)}`)}
      ${tile("Próxima franja", `<span style="color:${nt.color}">${thou(f.next_tier)}</span>`,
        `te faltan ${thou(f.need)}: unas ${f.wins_needed} ${f.wins_needed === 1 ? "victoria" : "victorias"} más que derrotas · ${f.p_tier10} % de llegar en 10 partidas, ${f.p_tier20} % en 20`,
        "", f.to_tier ? `La mitad de las rachas simuladas llegan en ${f.to_tier} partidas o menos.` : "Con tu forma actual, menos de la mitad de las rachas simuladas llegan en 50 partidas.")}
      ${risk ? tile(`Bajar de ${thou(f.floor)}`, `<span style="color:${fl.color}">${f.p_drop10} %</span>`, "probabilidad de caer a la franja anterior en las próximas 10 partidas", "down")
             : tile("En 7 días", f.week ? `~${thou(f.week)}` : "—", f.per_week ? `a tu ritmo (~${dec(f.per_week, 1)} partidas/semana): entre ${thou(f.week_lo)} y ${thou(f.week_hi)}` : "no has jugado Premier este mes")}
    </div><div class="fc-chart" id="fcChart"></div>
    <p class="aim-note"><span>Cómo se calcula: cada victoria te suma lo que te han sumado tus últimas victorias y cada derrota resta lo que te han restado las tuyas.</span>
      <span>La puntuación se mueve casi al azar alrededor de tu nivel, porque el emparejamiento te pone rivales parecidos y las rachas se frenan solas: tu forma reciente solo cuenta en las próximas 5 partidas.</span>
      ${bt ? `<span>Probada con tu historial (${bt.n} momentos), a 10 partidas vista esta previsión falla de media ±${thou(bt.mae)}; «te quedas igual», ±${thou(bt.mae_flat)}; la recta que usaba antes, ±${thou(bt.mae_linear)}.</span>` : ""}
      <span>${f.calibrated ? "La zona oscura es donde acabas la mitad de las veces y la clara, 8 de cada 10, sacadas de tus propios errores pasados a esa distancia." : "La zona oscura es donde acabas la mitad de las veces y la clara, 8 de cada 10 (simulación de 3.000 rachas)."}</span></p>`;
  drawForecast.last = f;
  drawForecast($("#fcChart"), f);
}
function drawForecast(el, f) {
  const W = Math.max(320, el.clientWidth || 900), H = 230, P = { l: 52, r: 14, t: 12, b: 26 };
  const hist = f.history.map(x => x.v), pr = f.projection, N = hist.length + pr.length;
  const all = [...hist, ...pr.map(p => p.lo), ...pr.map(p => p.hi)];
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * 0.08 || 100; lo -= pad; hi += pad;
  const x = i => P.l + i * (W - P.l - P.r) / (N - 1), y = v => P.t + (hi - v) / (hi - lo) * (H - P.t - P.b);
  const ticks = niceTicks(lo, hi, 5);
  const tiers = PREMIER_TIERS.filter(t => t.min > lo && t.min < hi);
  const last = hist.length - 1;
  const bandOf = (hiK, loK) => [`${x(last)},${y(hist[last])}`].concat(pr.map((p, k) => `${x(last + 1 + k).toFixed(1)},${y(p[hiK]).toFixed(1)}`), pr.slice().reverse().map((p, k) => `${x(last + pr.length - k).toFixed(1)},${y(p[loK]).toFixed(1)}`)).join(" ");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="Premier: historial y previsión">
    ${ticks.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/><text x="${P.l - 8}" y="${y(t) + 4}" text-anchor="end" class="ax">${thou(t)}</text>`).join("")}
    ${tiers.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t.min)}" y2="${y(t.min)}" stroke="${t.color}" stroke-dasharray="2 5" opacity=".8"/><text x="${W - P.r - 4}" y="${y(t.min) - 4}" text-anchor="end" class="ax" fill="${t.color}">${thou(t.min)}</text>`).join("")}
    <polygon points="${bandOf("hi", "lo")}" fill="rgb(var(--acc-rgb) / .12)"/>
    <polygon points="${bandOf("hi50", "lo50")}" fill="rgb(var(--acc-rgb) / .2)"/>
    <line x1="${x(last)}" x2="${x(last)}" y1="${P.t}" y2="${H - P.b}" stroke="var(--axis)" stroke-dasharray="3 4"/>
    <text x="${x(last) + 6}" y="${H - P.b + 16}" class="ax">hoy</text><text x="${P.l}" y="${H - P.b + 16}" class="ax">hace ${hist.length - 1} partidas</text><text x="${W - P.r}" y="${H - P.b + 16}" text-anchor="end" class="ax">+${pr.length} partidas</text>
    <polyline points="${hist.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}" fill="none" stroke="var(--neon)" stroke-width="2.2" stroke-linejoin="round" class="neon-line"/>
    <polyline points="${[`${x(last)},${y(hist[last])}`, ...pr.map((p, k) => `${x(last + 1 + k).toFixed(1)},${y(p.v).toFixed(1)}`)].join(" ")}" fill="none" stroke="var(--neon)" stroke-width="2" stroke-dasharray="6 5" opacity=".9"/>
    ${hist.map((v, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="2.6" fill="var(--neon)"><title>${date(f.history[i].at)}: ${thou(v)}</title></circle>`).join("")}
    ${pr.filter((p, k) => (k + 1) % 5 === 0).map(p => `<circle cx="${x(last + p.k).toFixed(1)}" cy="${y(p.v).toFixed(1)}" r="3.2" fill="var(--surface)" stroke="var(--neon)" stroke-width="1.6"><title>Dentro de ${p.k} partidas: ~${thou(p.v)} · la mitad de las veces entre ${thou(p.lo50)} y ${thou(p.hi50)} · 8 de cada 10, entre ${thou(p.lo)} y ${thou(p.hi)}</title></circle>`).join("")}
  </svg>`;
}
addEventListener("resize", () => { clearTimeout(drawForecast._t); drawForecast._t = setTimeout(() => $("#fcChart") && drawForecast.last && drawForecast($("#fcChart"), drawForecast.last), 200); });

// ---------- Mapas y vetos ----------
let vetoMode = null;
async function loadVeto() {
  const box = $("#veto");
  if (vetoMode == null) vetoMode = "premier";
  let v;
  try { v = await api("/api/stats/maps" + (vetoMode ? "?mode=" + vetoMode : "")); } catch { return; }
  if (!v.maps.length) { box.innerHTML = `<div class="empty">Sin partidas en este modo.</div>`; return; }
  const wr = (val, n) => val == null ? `<span class="muted">—</span>` : `<span class="${rateCls(val)}">${dec(val, 0)} %</span>${n != null ? ` <small class="muted">${n}</small>` : ""}`;
  // Escala común de la barra de márgenes: de lo más bajo a lo más alto (con un poco de aire)
  const ms = v.maps.filter(m => m.rounds_lo != null);
  const lo = Math.min(v.overall_rw - 5, ...ms.map(m => m.rounds_lo)) - 1, hi = Math.max(v.overall_rw + 5, ...ms.map(m => m.rounds_hi)) + 1;
  const X = val => (100 * (val - lo) / (hi - lo)).toFixed(1) + "%";
  const ci = m => m.rounds_wr == null ? "" : `<div class="veto-ci" title="${esc(MAPS(m.map))}: ${dec(m.rounds_wr, 1)} % de rondas ganadas (margen del 95 %: ${dec(m.rounds_lo, 1)}–${dec(m.rounds_hi, 1)} %). Tu media: ${dec(v.overall_rw, 1)} %. ${v.real_sd > 0 ? `Lo que se estima real: ${dec(m.est, 1)} % · ${m.p_better} % de probabilidad de que sea de verdad mejor que tu media.` : "Las diferencias entre tus mapas caben en el azar: en todos se espera tu media."}">
      <span class="trk"></span><span class="rng" style="left:${X(m.rounds_lo)};width:calc(${X(m.rounds_hi)} - ${X(m.rounds_lo)})"></span>
      <span class="avg" style="left:${X(v.overall_rw)}"></span><span class="dot ${m.p_better >= v.sure ? "up" : m.p_better <= 100 - v.sure ? "down" : ""}" style="left:${X(m.rounds_wr)}"></span></div>`;
  const badge = a => a === "elegir" ? `<span class="veto-b pick">Elegir</span>` : a === "banear" ? `<span class="veto-b ban">Banear</span>` :
    a === "tendencia" ? `<span class="veto-b lean" title="Es el mapa en el que mejor te va, pero sin seguridad: la diferencia cabe en el azar">mejor, sin seguridad</span>` :
    a === "evitar" ? `<span class="veto-b avoid" title="Es el mapa en el que peor te va, pero sin seguridad: la diferencia cabe en el azar">peor, sin seguridad</span>` : "";
  const sure = v.pick.length || v.ban.length;
  const verdict = sure ? "" : `<p class="veto-verdict">Ningún mapa destaca con seguridad: ${v.real_sd > 0 ? `la diferencia real entre tus mapas es de unos ${dec(v.real_sd, 1)} puntos de rondas ganadas` : "las diferencias entre tus mapas caben en lo que daría el azar"}. ${v.lean_pick ? `Si tienes que elegir, tus números apuntan a <b>${esc(MAPS(v.lean_pick))}</b>` : ""}${v.lean_ban ? `${v.lean_pick ? "; si tienes que banear, a" : "Si tienes que banear, tus números apuntan a"} <b>${esc(MAPS(v.lean_ban))}</b>` : ""}${v.lean_pick || v.lean_ban ? "." : ""} Mejor elige por el que mejor conozcas (estrategias, granadas) y banea el que menos te guste.</p>`;
  box.innerHTML = `
    <div class="veto-top">
      <div class="seg" id="vetoSeg">${[["premier", "Premier"], ["competitive", "Competitivo"], ["", "Todos los modos"]].map(([k, l]) => `<button data-m="${k}"${k === vetoMode ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
      <div class="veto-sum">${v.pick.length ? `<span class="veto-b pick">Elegir</span> ${v.pick.map(m => `<b>${esc(MAPS(m))}</b>`).join(" y ")}` : ""}
        ${v.ban.length ? `<span class="veto-b ban">Banear</span> ${v.ban.map(m => `<b>${esc(MAPS(m))}</b>`).join(" y ")}` : ""}</div>
    </div>${verdict}
    <div class="table-wrap"><table class="veto-t"><thead><tr><th>Mapa</th><th title="Punto: % de rondas ganadas · barra: margen del 95 % · raya: tu media">Rondas ganadas</th><th class="n">% Rondas</th><th class="n">% Vic.</th><th class="n">Últimas 15</th><th class="n">Rating</th><th class="n">K/D</th><th class="n">Rondas T</th><th class="n">Rondas CT</th><th class="n">Última</th></tr></thead><tbody>
    ${v.maps.map(m => `<tr class="${m.in_pool ? "" : "off"}"><td><b>${esc(MAPS(m.map))}</b> ${badge(m.advice)}${m.in_pool ? "" : ` <small class="muted" title="No lo has jugado en los últimos ${v.pool_days} días">fuera de rotación</small>`}</td>
      <td class="veto-bar">${ci(m)}</td>
      <td class="n">${m.rounds_wr == null ? "—" : `<span class="${m.p_better >= v.sure ? "up" : m.p_better <= 100 - v.sure ? "down" : ""}">${dec(m.rounds_wr, 1)} %</span>`}</td>
      <td class="n">${wr(m.winrate, m.n)}</td><td class="n">${wr(m.recent_wr)}</td><td class="n">${ratingNum(m.rating)}</td><td class="n">${dec(m.kd, 2)}</td>
      <td class="n">${wr(m.t_wr, m.t_n || null)}</td><td class="n">${wr(m.ct_wr, m.ct_n || null)}</td><td class="n muted">${shortDate(m.last)}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="aim-note">Se mira el % de rondas ganadas, que dice mucho más que ganar o perder (un 11-13 no es un 3-13). El margen es real: las rondas de una misma partida van juntas (tu equipo, el rival, el día) y en tus partidas valen como 1 de cada ${dec(v.deff, 1)} rondas sueltas. Las partidas de hace un año cuentan algo menos de la mitad. Solo se recomienda elegir o banear con un ${v.sure} % de seguridad de que el mapa es de verdad mejor o peor que tu media (${dec(v.overall_rw, 1)} % de rondas, ${dec(v.overall_wr, 1)} % de victorias); las rondas T/CT salen de tus demos. Probado con tu historial: elegir por el % de victorias de cada mapa no acertaba más partidas que fijarse en tu % general.</p>`;
  $("#vetoSeg").onclick = e => { const b = e.target.closest("button"); if (b) { vetoMode = b.dataset.m; loadVeto(); } };
}

// ---------- Comparar periodos (o dos partidas) ----------
let cmpState = { mode: "periods", preset: "30" };
const isoDay = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
function cmpRanges(p) {
  const t = new Date(); t.setHours(0, 0, 0, 0);
  const add = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  if (p === "7" || p === "30") { const n = +p; return { a: [add(t, -n + 1), t], b: [add(t, -2 * n + 1), add(t, -n)], la: `Últimos ${n} días`, lb: `${n} días anteriores` }; }
  if (p === "month") {
    const a0 = new Date(t.getFullYear(), t.getMonth(), 1), b0 = new Date(t.getFullYear(), t.getMonth() - 1, 1), b1 = add(a0, -1);
    const mn = d => d.toLocaleDateString("es-ES", { month: "long" });
    return { a: [a0, t], b: [b0, b1], la: `Este mes (${mn(a0)})`, lb: `Mes anterior (${mn(b0)})` };
  }
  if (p === "year") return { a: [new Date(t.getFullYear(), 0, 1), t], b: [new Date(t.getFullYear() - 1, 0, 1), new Date(t.getFullYear() - 1, 11, 31)], la: `Este año`, lb: `Año pasado` };
  return null;
}
function initCompare() {
  const box = $("#compare");
  if (box.dataset.ready) { runCompare(); return; }
  box.dataset.ready = "1";
  const r = cmpRanges("30");
  box.innerHTML = `
    <div class="cmp-top">
      <div class="seg" id="cmpMode"><button data-m="periods" class="on">Periodos</button><button data-m="matches">Dos partidas</button></div>
      <div id="cmpPeriods" class="cmp-ctl">
        <label>Comparar <select id="cmpPreset"><option value="7">Últimos 7 días con los 7 anteriores</option><option value="30" selected>Últimos 30 días con los 30 anteriores</option><option value="month">Este mes con el anterior</option><option value="year">Este año con el pasado</option><option value="custom">Fechas a mano…</option></select></label>
        <span id="cmpCustom" hidden><label>A <input type="date" id="cA0" value="${isoDay(r.a[0])}"> – <input type="date" id="cA1" value="${isoDay(r.a[1])}"></label>
          <label>B <input type="date" id="cB0" value="${isoDay(r.b[0])}"> – <input type="date" id="cB1" value="${isoDay(r.b[1])}"></label></span>
      </div>
      <div id="cmpMatches" class="cmp-ctl" hidden><label>Partida A <select id="cmA"></select></label><label>Partida B <select id="cmB"></select></label></div>
    </div>
    <div id="cmpOut"></div>`;
  $("#cmpMode").onclick = e => { const b = e.target.closest("button"); if (!b) return; cmpState.mode = b.dataset.m; $("#cmpMode").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); $("#cmpPeriods").hidden = cmpState.mode !== "periods"; $("#cmpMatches").hidden = cmpState.mode !== "matches"; runCompare(); };
  $("#cmpPreset").onchange = e => { cmpState.preset = e.target.value; $("#cmpCustom").hidden = e.target.value !== "custom"; runCompare(); };
  ["#cA0", "#cA1", "#cB0", "#cB1"].forEach(s => $(s).onchange = runCompare);
  ["#cmA", "#cmB"].forEach(s => $(s).onchange = runCompare);
  enhanceAllSelects(box);
  runCompare();
}
async function runCompare() {
  const out = $("#cmpOut"); if (!out) return;
  if (cmpState.mode === "matches") return runCompareMatches(out);
  let a0, a1, b0, b1, la = "Periodo A", lb = "Periodo B";
  if (cmpState.preset === "custom") { a0 = $("#cA0").value; a1 = $("#cA1").value; b0 = $("#cB0").value; b1 = $("#cB1").value; la = `${shortDate(a0)} – ${shortDate(a1)}`; lb = `${shortDate(b0)} – ${shortDate(b1)}`; }
  else { const r = cmpRanges(cmpState.preset); [a0, a1, b0, b1] = [...r.a, ...r.b].map(isoDay); la = r.la; lb = r.lb; }
  const p = new URLSearchParams({ a_from: a0, a_to: a1, b_from: b0, b_to: b1 });
  if ($("#fMode").value) p.set("mode", $("#fMode").value);
  if ($("#fMap").value) p.set("map", $("#fMap").value);
  let d; try { d = await api("/api/stats/compare?" + p); } catch { return; }
  if (d.error) { out.innerHTML = `<div class="empty">${esc(d.error)}</div>`; return; }
  const A = d.a, B = d.b;
  const rows = [["Partidas", "matches", 0], ["% de victorias", "winrate", 1, " %"], ["Rating", "rating", 2], ["K/D", "kd", 2], ["ADR", "adr", 1], ["% headshots", "hs", 1, " %"], ["KAST", "kast", 1, " %"], ["Duelos iniciales ganados", "opening", 1, " %"], ["MVPs", "mvps", 0]];
  out.innerHTML = cmpTable(la, lb, rows.map(([l, k, dd, suf = ""]) => [l, A[k], B[k], dd, suf, k !== "matches" && k !== "mvps"]),
    [["Premier", A.premier_delta != null ? `<span class="${A.premier_delta >= 0 ? "up" : "down"}">${sgn(A.premier_delta, 0, thou)}</span>` : "—", B.premier_delta != null ? `<span class="${B.premier_delta >= 0 ? "up" : "down"}">${sgn(B.premier_delta, 0, thou)}</span>` : "—"],
     ["Mapa más jugado", A.top_map ? esc(MAPS(A.top_map)) : "—", B.top_map ? esc(MAPS(B.top_map)) : "—"]]) +
    `<p class="aim-note">Se aplican los filtros de modo y mapa de arriba. Verde = el periodo A es mejor.</p>`;
}
function cmpTable(la, lb, rows, extra = []) {
  return `<div class="table-wrap"><table class="cmp-t"><thead><tr><th></th><th class="n">${esc(la)}</th><th class="n">${esc(lb)}</th><th class="n">Diferencia</th></tr></thead><tbody>
    ${rows.map(([l, a, b, d, suf, judge, lowGood]) => {
      const df = a != null && b != null ? a - b : null;
      const cls = !judge || df == null || Math.abs(df) < 10 ** -d / 2 ? "" : (df > 0) !== !!lowGood ? "up" : "down";
      return `<tr><td>${l}</td><td class="n"><b>${a == null ? "—" : dec(a, d) + suf}</b></td><td class="n">${b == null ? "—" : dec(b, d) + suf}</td><td class="n ${cls}">${df == null ? "—" : sgn(df, d) + suf}</td></tr>`;
    }).join("")}
    ${extra.map(([l, a, b]) => `<tr><td>${l}</td><td class="n">${a}</td><td class="n">${b}</td><td></td></tr>`).join("")}
  </tbody></table></div>`;
}
let cmpMatchList = null;
async function runCompareMatches(out) {
  if (!cmpMatchList) {
    cmpMatchList = (await api("/api/matches")).filter(m => m.status === "finished").slice(0, 80);
    const opts = cmpMatchList.map(m => `<option value="${m.id}">${shortDate(m.played_at)} · ${esc(MAPS(m.map))} ${m.my_score}–${m.enemy_score} (${resLabel(m.result)})</option>`).join("");
    $("#cmA").innerHTML = opts; $("#cmB").innerHTML = opts;
    if (cmpMatchList[1]) $("#cmB").value = String(cmpMatchList[1].id);
    enhanceAllSelects($("#compare"));
  }
  const [a, b] = await Promise.all([api("/api/match/" + $("#cmA").value), api("/api/match/" + $("#cmB").value)]);
  const st = d => { const m = d.match, r = m.rounds || 0; return { rating: m.rating, k: m.kills, d: m.deaths, a: m.assists, kd: m.deaths ? m.kills / m.deaths : null, adr: m.damage != null && r ? m.damage / r : null, hs: m.hs_kills != null && m.kills ? 100 * m.hs_kills / m.kills : null, kast: m.kast_rounds != null && r ? 100 * m.kast_rounds / r : null, util: m.utility_damage, fl: m.enemies_flashed, mvps: m.mvps, rounds: r }; };
  const A = st(a), B = st(b), lab = d => `${MAPS(d.match.map)} ${d.match.my_score}–${d.match.enemy_score}`;
  const rows = [["Rating", "rating", 2], ["Bajas", "k", 0], ["Muertes", "d", 0, "", true, true], ["Asistencias", "a", 0], ["K/D", "kd", 2], ["ADR", "adr", 1], ["% headshots", "hs", 0, " %"], ["KAST", "kast", 0, " %"], ["Daño con granadas", "util", 0], ["Rivales cegados", "fl", 0], ["MVPs", "mvps", 0], ["Rondas", "rounds", 0, "", false]];
  out.innerHTML = cmpTable(lab(a), lab(b), rows.map(([l, k, d, suf = "", judge = true, lowGood]) => [l, A[k], B[k], d, suf, judge, lowGood]),
    [["Fecha", date(a.match.played_at), date(b.match.played_at)], ["Resultado", resWord(a.match.result), resWord(b.match.result)]]);
}

// ---------- Compañeros frecuentes ----------
async function loadMates() {
  const box = $("#mates");
  let t; try { t = await api("/api/stats/teammates?" + qs()); } catch { return; }
  $("#matesTag").textContent = `${t.matches} partidas con demo`;
  if (!t.players.length) { box.innerHTML = `<div class="empty">Aún no hay partidas con demo en las que se vea a tus compañeros.</div>`; return; }
  box.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Jugador</th><th class="n">Partidas juntos</th><th class="n">V–D</th><th class="n">% Vic.</th><th class="n">Su rating</th><th class="n">Tu rating con él</th><th class="n">Última</th></tr></thead><tbody>
    ${t.players.map(p => `<tr><td><b>${esc(p.name || "?")}</b></td><td class="n">${p.n}</td><td class="n"><span class="up">${p.wins}</span>–<span class="down">${p.n - p.wins}</span></td>
      <td class="n"><span class="${t.base_wr == null || p.n < 2 ? "" : p.winrate > t.base_wr + 5 ? "up" : p.winrate < t.base_wr - 5 ? "down" : ""}">${dec(p.winrate, 0)} %</span></td>
      <td class="n">${ratingNum(p.their_rating)}</td><td class="n">${ratingNum(p.my_rating)}</td><td class="n muted">${shortDate(p.last)}</td></tr>`).join("")}
  </tbody></table></div>
  <p class="aim-note">Solo partidas con demo (las importadas de csstats no dicen quién jugó contigo). Tu % de victorias en esas partidas es ${dec(t.base_wr, 0)} % y tu rating medio ${dec(t.base_rating, 2)}: verde = te va mejor con esa persona.</p>`;
}

// ---------- Aviso de descanso (tilt) ----------
async function loadTilt() {
  const el = $("#tiltBanner");
  let s; try { s = await api("/api/tilt"); } catch { return; }
  const key = "cs2fp.tiltHidden";
  if (!s.enabled || !s.tilt || localStorage.getItem(key) === s.session_start + "|" + s.streak) { el.hidden = true; return; }
  const txt = s.reasons.join("; ");
  el.hidden = false;
  el.innerHTML = `<div class="tilt-ico" aria-hidden="true">☕</div><div><b>¿Un descanso?</b> ${esc(txt[0].toUpperCase() + txt.slice(1))}. Levántate 10–15 minutos, bebe agua y vuelve con la cabeza fría.</div>
    <button class="btn ghost" id="tiltHide">Entendido</button>`;
  $("#tiltHide").onclick = () => { localStorage.setItem(key, s.session_start + "|" + s.streak); el.hidden = true; };
}

// ============================================================ HISTORIAL DEL INVENTARIO
let invRange = "90";
function renderInvHistory(el, hist) {
  const ranges = [["7", "7 días"], ["30", "30 días"], ["90", "90 días"], ["all", "Todo"]];
  const draw = () => {
    const now = new Date(hist[hist.length - 1].at).getTime();
    let pts = invRange === "all" ? hist : hist.filter(h => now - new Date(h.at).getTime() <= +invRange * 864e5);
    if (pts.length < 2) pts = hist.slice(-2);
    const vals = pts.map(p => p.total_eur), first = vals[0], lastV = vals[vals.length - 1], ch = lastV - first;
    const W = Math.max(320, el.clientWidth || 900), H = 170, P = { l: 64, r: 12, t: 10, b: 24 };
    let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * .12 || Math.max(1, hi * .02); lo -= pad; hi += pad;
    const t0 = new Date(pts[0].at).getTime(), t1 = new Date(pts[pts.length - 1].at).getTime() || t0 + 1;
    const x = t => P.l + (new Date(t).getTime() - t0) / ((t1 - t0) || 1) * (W - P.l - P.r), y = v => P.t + (hi - v) / (hi - lo) * (H - P.t - P.b);
    const line = pts.map(p => `${x(p.at).toFixed(1)},${y(p.total_eur).toFixed(1)}`).join(" ");
    const ticks = niceTicks(lo, hi, 4);
    el.innerHTML = `
      <div class="ih-head"><div class="seg" id="ihSeg">${ranges.map(([k, l]) => `<button data-r="${k}"${k === invRange ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
        <div class="ih-stats"><span>Cambio <b class="${ch >= 0 ? "up" : "down"}">${ch >= 0 ? "+" : ""}${eur(ch)}</b> <small class="${ch >= 0 ? "up" : "down"}">(${ch >= 0 ? "+" : ""}${dec(first ? 100 * ch / first : 0, 1)} %)</small></span>
          <span>Máx. <b>${eur(Math.max(...vals))}</b></span><span>Mín. <b>${eur(Math.min(...vals))}</b></span></div></div>
      <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="Evolución del valor del inventario">
        <defs><linearGradient id="ihFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="rgb(var(--acc-rgb) / .35)"/><stop offset="1" stop-color="rgb(var(--acc-rgb) / 0)"/></linearGradient></defs>
        ${ticks.map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/><text x="${P.l - 8}" y="${y(t) + 4}" text-anchor="end" class="ax">${thou(t)} €</text>`).join("")}
        <polygon points="${x(pts[0].at)},${H - P.b} ${line} ${x(pts[pts.length - 1].at)},${H - P.b}" fill="url(#ihFill)"/>
        <polyline points="${line}" fill="none" stroke="var(--neon)" stroke-width="2" stroke-linejoin="round" class="neon-line"/>
        <text x="${P.l}" y="${H - 6}" class="ax">${shortDate(pts[0].at)}</text><text x="${W - P.r}" y="${H - 6}" text-anchor="end" class="ax">${shortDate(pts[pts.length - 1].at)}</text>
        <line id="ihX" y1="${P.t}" y2="${H - P.b}" stroke="var(--axis)" visibility="hidden"/><circle id="ihDot" r="4.5" fill="var(--neon)" visibility="hidden"/>
        <rect id="ihHit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent"/>
      </svg>`;
    $("#ihSeg").onclick = e => { const b = e.target.closest("button"); if (b) { invRange = b.dataset.r; draw(); } };
    const svg = el.querySelector("svg"), tip = $("#tip");
    el.querySelector("#ihHit").onmousemove = e => {
      const r = svg.getBoundingClientRect(), mx = (e.clientX - r.left) * W / r.width;
      let i = 0, best = 1e9; pts.forEach((p, j) => { const dd = Math.abs(x(p.at) - mx); if (dd < best) { best = dd; i = j; } });
      const p = pts[i], cx = x(p.at), cy = y(p.total_eur);
      el.querySelector("#ihDot").setAttribute("cx", cx); el.querySelector("#ihDot").setAttribute("cy", cy); el.querySelector("#ihDot").setAttribute("visibility", "visible");
      const xl = el.querySelector("#ihX"); xl.setAttribute("x1", cx); xl.setAttribute("x2", cx); xl.setAttribute("visibility", "visible");
      const df = p.total_eur - first;
      tip.hidden = false;
      tip.innerHTML = `<b>${eur(p.total_eur)}</b><br>${date(p.at)}<br><span class="${df >= 0 ? "up" : "down"}">${df >= 0 ? "+" : ""}${eur(df)}</span> desde el inicio del rango`;
      tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = (e.clientY - tip.offsetHeight - 10) + "px";
    };
    el.querySelector("#ihHit").onmouseleave = () => { tip.hidden = true; ["#ihDot", "#ihX"].forEach(q => el.querySelector(q).setAttribute("visibility", "hidden")); };
  };
  draw();
}

// ============================================================ TARJETAS PNG PARA COMPARTIR
function cardCanvas() {
  const c = document.createElement("canvas"); c.width = 1200; c.height = 630;
  const g = c.getContext("2d"), acc = themeRGB("--acc-rgb"), a2 = themeRGB("--acc2-rgb"), neon = themeRGB("--neon-rgb");
  const rgb = (v, a = 1) => `rgba(${v[0]},${v[1]},${v[2]},${a})`;
  const bg = g.createLinearGradient(0, 0, 1200, 630); bg.addColorStop(0, "#0d0817"); bg.addColorStop(1, "#160d26");
  g.fillStyle = bg; g.fillRect(0, 0, 1200, 630);
  const glow = g.createRadialGradient(150, -40, 10, 150, -40, 700); glow.addColorStop(0, rgb(a2, .45)); glow.addColorStop(1, rgb(a2, 0));
  g.fillStyle = glow; g.fillRect(0, 0, 1200, 630);
  const glow2 = g.createRadialGradient(1150, 650, 10, 1150, 650, 600); glow2.addColorStop(0, rgb(neon, .22)); glow2.addColorStop(1, rgb(neon, 0));
  g.fillStyle = glow2; g.fillRect(0, 0, 1200, 630);
  g.strokeStyle = rgb(acc, .9); g.lineWidth = 3; g.shadowColor = rgb(acc, .9); g.shadowBlur = 18;
  rr(g, 18, 18, 1164, 594, 26); g.stroke(); g.shadowBlur = 0;
  g.font = "800 34px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = "#f3eefb"; g.fillText("CS2", 60, 82);
  g.fillStyle = rgb(neon); g.shadowColor = rgb(neon, .9); g.shadowBlur = 16; g.fillText("STATS", 60 + g.measureText("CS2 ").width, 82); g.shadowBlur = 0;
  return { c, g, acc, a2, neon, rgb };
}
function rr(g, x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
function cardTiles(k, tiles, y0) {
  const { g, acc, rgb } = k, cols = 4, w = 252, h = 118, gap = 20, x0 = 60;
  tiles.forEach(([l, v, sub, color], i) => {
    const x = x0 + (i % cols) * (w + gap), y = y0 + Math.floor(i / cols) * (h + gap);
    g.fillStyle = "rgba(255,255,255,.05)"; rr(g, x, y, w, h, 16); g.fill();
    g.strokeStyle = rgb(acc, .35); g.lineWidth = 1.5; g.stroke();
    g.fillStyle = rgb(acc); g.fillRect(x, y + 16, 4, h - 32);
    g.fillStyle = "#c9bedb"; g.font = "600 19px 'Segoe UI', system-ui, sans-serif"; g.fillText(l, x + 22, y + 34);
    g.fillStyle = color || "#ffffff"; g.font = "800 42px 'Segoe UI', system-ui, sans-serif"; g.fillText(v, x + 22, y + 82);
    if (sub) { g.fillStyle = "#8d82a0"; g.font = "16px 'Segoe UI', system-ui, sans-serif"; g.fillText(sub, x + 22, y + 104); }
  });
}
// Tarjetas PNG: van a su carpeta (Configuración → Archivos guardados) o, si está activado, al «Guardar como»
function cardDownload(c, name) {
  if (cardDownload.discord) { const txt = cardDownload.discord; cardDownload.discord = null; Discord.sendCanvas(c, txt, name); return; }
  c.toBlob(async b => {
    toast("Guardando la tarjeta… (si sale una ventana de Windows, elige dónde)", 60000);
    try {
      const r = await fetch("/api/saves/png?name=" + encodeURIComponent(name), { method: "POST", body: b });
      const d = await r.json();
      if (d.cancelled) { toast("No se ha guardado la tarjeta"); return; }
      if (!r.ok || !d.ok) throw new Error(d.message || r.status);
      toast("Tarjeta guardada en " + d.path, 6000);
    } catch (e) { toast("No se pudo guardar la tarjeta: " + (e.message || e), 6000); }
  }, "image/png");
}
// Las tarjetas PNG también van a Discord: se dibujan igual y, en vez de guardarse, se envían
function cardToDiscord(text, fn, ...args) { cardDownload.discord = text; try { fn(...args); } finally { setTimeout(() => { cardDownload.discord = null; }, 0); } }
function exportSeasonCard() {
  if (!summaryData) return;
  const k = cardCanvas(), { g } = k, K = summaryData.kpis, p = summaryData.premier;
  const filt = [$("#fMode").value && (MODES[$("#fMode").value] || $("#fMode").value), $("#fMap").value && MAPS($("#fMap").value), $("#fLast").value && `últimas ${$("#fLast").value}`].filter(Boolean).join(" · ") || "Todas mis partidas";
  g.fillStyle = "#c9bedb"; g.font = "600 24px 'Segoe UI', system-ui, sans-serif"; g.fillText(`Resumen · ${filt}`, 60, 130);
  if (p) {
    const t = premierTier(p.premier_new);
    g.textAlign = "right"; g.fillStyle = "#c9bedb"; g.font = "700 18px 'Segoe UI', system-ui, sans-serif"; g.fillText("PREMIER", 1140, 64);
    g.fillStyle = t.color; g.shadowColor = t.color; g.shadowBlur = 14; g.font = "italic 800 54px 'Segoe UI', system-ui, sans-serif"; g.fillText(thou(p.premier_new), 1140, 120); g.shadowBlur = 0; g.textAlign = "left";
  }
  cardTiles(k, [
    ["Partidas", thou(K.matches), `${K.wins} V · ${K.losses} D`], ["% Victorias", K.winrate != null ? dec(K.winrate, 1) + " %" : "—", ""],
    ["Rating", dec(K.rating, 2), "", K.rating >= 1.1 ? "#4ade80" : K.rating >= 0.95 ? "#fbbf24" : "#f87171"], ["K/D", dec(K.kd, 2), `${thou(K.kills || 0)} bajas`],
    ["ADR", dec(K.adr, 1), "daño por ronda"], ["HS %", K.hs != null ? dec(K.hs, 1) + " %" : "—", ""],
    ["Multikills", thou((K.k3 || 0) + (K.k4 || 0) + (K.k5 || 0)), `ACE ${K.k5 || 0} · 4K ${K.k4 || 0}`], ["MVPs", thou(K.mvps || 0), ""],
  ], 215);
  g.fillStyle = "#8d82a0"; g.font = "17px 'Segoe UI', system-ui, sans-serif"; g.fillText(`Generado el ${new Date().toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" })} con CS2 STATS`, 60, 585);
  cardDownload(k.c, `cs2-resumen-${isoDay(new Date())}.png`);
}
function exportMatchCard(d) {
  const m = d.match, k = cardCanvas(), { g } = k;
  const r = m.rounds || 0, adr = m.damage != null && r ? m.damage / r : null, hs = m.hs_kills != null && m.kills ? 100 * m.hs_kills / m.kills : null, kast = m.kast_rounds != null && r ? 100 * m.kast_rounds / r : null;
  const col = m.result === "W" ? "#4ade80" : m.result === "L" ? "#f87171" : "#fbbf24";
  g.fillStyle = "#ffffff"; g.font = "800 52px 'Segoe UI', system-ui, sans-serif"; g.fillText(MAPS(m.map), 60, 150);
  const mw = g.measureText(MAPS(m.map) + "  ").width;
  g.fillStyle = col; g.shadowColor = col; g.shadowBlur = 14; g.fillText(`${m.my_score}–${m.enemy_score}`, 60 + mw, 150); g.shadowBlur = 0;
  g.fillStyle = "#c9bedb"; g.font = "600 22px 'Segoe UI', system-ui, sans-serif";
  g.fillText(`${resWord(m.result)} · ${MODES[m.mode] || m.mode || ""} · ${new Date(m.played_at).toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" })}`, 60, 188);
  if (m.premier_new) {
    const t = premierTier(m.premier_new), pd = m.premier_old ? m.premier_new - m.premier_old : null;
    g.textAlign = "right"; g.fillStyle = "#c9bedb"; g.font = "700 18px 'Segoe UI', system-ui, sans-serif"; g.fillText("PREMIER", 1140, 64);
    g.fillStyle = t.color; g.shadowColor = t.color; g.shadowBlur = 14; g.font = "italic 800 50px 'Segoe UI', system-ui, sans-serif"; g.fillText(thou(m.premier_new), 1140, 118); g.shadowBlur = 0;
    if (pd != null) { g.fillStyle = pd >= 0 ? "#4ade80" : "#f87171"; g.font = "700 22px 'Segoe UI', system-ui, sans-serif"; g.fillText(sgn(pd, 0, thou), 1140, 150); }
    g.textAlign = "left";
  }
  cardTiles(k, [
    ["K / D / A", `${m.kills}/${m.deaths}/${m.assists}`, ""], ["Rating", dec(m.rating, 2), "", m.rating >= 1.1 ? "#4ade80" : m.rating >= 0.95 ? "#fbbf24" : "#f87171"],
    ["ADR", dec(adr, 1), "daño por ronda"], ["HS %", hs != null ? dec(hs, 0) + " %" : "—", ""],
    ["KAST", kast != null ? dec(kast, 0) + " %" : "—", ""], ["Multikills", m.k3 != null ? `${(m.k3 || 0) + (m.k4 || 0) + (m.k5 || 0)}` : "—", m.k3 != null ? `3K ${m.k3} · 4K ${m.k4} · ACE ${m.k5}` : ""],
    ["Daño granadas", m.utility_damage != null ? thou(m.utility_damage) : "—", ""], ["MVPs", thou(m.mvps || 0), ""],
  ], 230);
  if (d.rounds?.length) {
    const n = d.rounds.length, w = Math.min(38, (1080 - (n - 1) * 4) / n);
    d.rounds.forEach((rd, i) => { g.fillStyle = rd.won ? "rgba(74,222,128,.85)" : "rgba(248,113,113,.75)"; rr(g, 60 + i * (w + 4), 530, w, 16, 4); g.fill(); });
  }
  g.fillStyle = "#8d82a0"; g.font = "17px 'Segoe UI', system-ui, sans-serif"; g.fillText("CS2 STATS", 60, 590);
  cardDownload(k.c, `cs2-${MAPS(m.map).toLowerCase()}-${(m.played_at || "").slice(0, 10)}.png`);
}
$("#btnCardSeason").onclick = e => { e.stopPropagation(); exportSeasonCard(); };

// ============================================================ BÚSQUEDA RÁPIDA (Ctrl+K)
const norm = s => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
let palItems = [], palSel = 0, palMatches = null, palReplays = null;
function palBase() {
  const it = [];
  const view = (l, h, k) => it.push({ g: "Ir a", l, k: k || l, run: () => { location.hash = h; } });
  view("Estadísticas", "#", "estadisticas inicio resumen"); view("Extras", "#extras"); view("Análisis", "#analisis"); view("Replay", "#replay", "replay repeticion 2d"); view("Lineups", "#lineups", "lineups granadas humos smokes flashes molotov pros"); view("Mapas", "#mapas", "mapas callouts zonas nombres pit larga corta banana ventana"); view("Binds", "#binds", "binds teclas teclado bind consola compras granadas autoexec"); view("Miras", "#binds", "mira miras crosshair codigo pros compañeros"); view("Noticias", "#noticias", "noticias parche market");
  document.querySelectorAll("details.fold[data-key]").forEach(d => {
    const h = d.querySelector("summary h2"); if (!h || d.hidden) return;
    const title = [...h.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join("").trim();
    const where = Object.entries(VIEWS).find(([, sel]) => d.closest(sel))?.[0];
    it.push({ g: "Sección", l: title, sub: VIEW_TITLES[where] || "", k: title + " " + (h.querySelector(".tag")?.textContent || ""), run: () => goSection(d.dataset.key) });
  });
  SET_PAGES.forEach(p => it.push({ g: "Configuración", l: p.label, k: "ajustes configuracion opciones " + p.label, run: () => { settingsPage = p.id; openSettings(); } }));
  const act = (l, k, run) => it.push({ g: "Acción", l, k: l + " " + k, run });
  act("Buscar demos nuevas", "escanear importar", () => $("#btnScan").click());
  act("Plegar o desplegar todas las secciones", "plegar desplegar todo", () => $("#btnToggleAll").click());
  act("Tarjeta PNG del resumen", "exportar imagen compartir", exportSeasonCard);
  act("Enviar tu resumen a Discord", "discord compartir tarjeta", () => cardToDiscord("📊 Mi resumen en CS2", exportSeasonCard));
  act("Montaje automático de la semana", "clip video montaje mejores jugadas semana", () => autoMontage("week"));
  act("Configurar Discord (webhook)", "discord webhook compartir", () => { settingsPage = "discord"; openSettings(); });
  act("Actualizar el inventario", "skins csfloat precios", async () => { await fetch("/api/inventory/refresh", { method: "POST" }); toast("Actualizando el inventario…"); loadInventory(); });
  act("Practicar los callouts de un mapa", "callouts zonas nombres aprender quiz mapas", () => window.Mapas && Mapas.open({ mode: "quiz" }));
  act("Tu rendimiento por zona del mapa", "callouts zonas kills muertes mapas donde mueres", () => window.Mapas && Mapas.open({ mode: "stats" }));
  act("Practicar dónde te matan", "donde me matan muertes practicar setpos bot servidor angulos mapas", () => window.Mapas && Mapas.open({ mode: "deaths" }));
  act("Preparar binds de teclas", "binds teclas teclado bind consola compras granadas autoexec", () => { location.hash = "#binds"; });
  act("Estado en Discord mientras juegas", "discord rich presence estado actividad jugando", () => { settingsPage = "discord"; openSettings(); });
  act("Jugadas con tus notas de la Replay", "notas dibujos pizarra replay", () => openBuscador({ det: ["nota"], who: "all", tipo: "" }));
  act("Resumen del año (tu año en CS2)", "wrapped año resumen anual", () => window.Wrapped && Wrapped.open());
  act("Exportar datos a Excel, CSV o JSON", "exportar excel csv json descargar datos", () => { settingsPage = "exportar"; openSettings(); });
  act("Hacer copia de seguridad", "backup", async () => { const r = await postJSON("/api/utils/backup"); toast(r.message, 5000); });
  act("Cambiar tema claro / oscuro", "apariencia modo noche dia", () => { const o = cs2Look.get(); const dark = o.theme === "dark" || (o.theme === "auto" && !matchMedia("(prefers-color-scheme: light)").matches); cs2Look.save({ ...o, theme: dark ? "light" : "dark" }); });
  act("Modo compacto sí / no", "apariencia densidad", () => { const o = cs2Look.get(), on = o.density === "compact"; cs2Look.save({ ...o, density: on ? "normal" : "compact" }); toast(on ? "Modo compacto desactivado" : "Modo compacto activado"); });
  act("Modo streamer sí / no (ocultar nombres)", "privacidad streamer nombres ocultar directo", () => { const o = cs2Look.get(); cs2Look.save({ ...o, streamer: !o.streamer }); toast(o.streamer ? "Modo streamer desactivado" : "Modo streamer: los nombres de los demás jugadores quedan ocultos"); });
  act("Personalizar la apariencia (temas, colores, letra)", "apariencia tema color fuente letra fondo personalizar", () => { settingsPage = "apariencia"; openSettings(); });
  (palMatches || []).forEach(m => {
    const lab = `${MAPS(m.map)} ${m.my_score}–${m.enemy_score} · ${shortDate(m.played_at)}`;
    it.push({ g: "Partidas", l: lab, sub: resWord(m.result) + (m.rating != null ? ` · rating ${dec(m.rating, 2)}` : ""), k: `partida ${m.map} ${MAPS(m.map)} ${shortDate(m.played_at)} ${resWord(m.result)}`, run: () => openMatch(m.id) });
  });
  (palReplays || []).forEach(m => it.push({ g: "Replay", l: `Replay de ${MAPS(m.map)} ${m.my_score}–${m.enemy_score}`, sub: shortDate(m.played_at), k: `replay repeticion ver ${m.map} ${MAPS(m.map)} ${shortDate(m.played_at)}`, run: () => Replay.open(m.id, 1) }));
  if (palReplays?.length) it.push({ g: "Análisis", l: "Informe post-partida de la última", k: "informe post partida ultima analisis", run: () => openPostmatch(null) });
  if (palReplays?.length && typeof openBuscador === "function") {   // Buscador de jugadas
    [["Buscar jugadas", "", null, "buscador jugadas rondas"], ["Tus ACE", "ace", null, "ace 5 bajas"], ["Tus clutch ganados", "clutch", null, "clutch 1v"],
     ["Defusas ninja", "", ["ninja"], "defusa ninja bomba"], ["Bajas a través de humo", "", ["smoke"], "humo smoke"],
     ["Bajas con cuchillo", "", ["knife"], "cuchillo knife"], ["Rondas ganadas en eco", "", ["eco_win"], "eco"]]
      .forEach(([l, tipo, det, k]) => it.push({ g: "Jugadas", l, k: "jugadas buscador " + k, run: () => openBuscador({ tipo, det: det || [], who: "me" }) }));
  }
  return it;
}
function palFilter(q) {
  const toks = norm(q).split(/\s+/).filter(Boolean);
  const scored = [];
  palItems.forEach((it, i) => {
    const hay = norm(it.l + " " + (it.k || "") + " " + it.g);
    if (!toks.every(t => hay.includes(t))) return;
    let s = 0; const ln = norm(it.l);
    toks.forEach(t => { if (ln.startsWith(t)) s += 6; else if (ln.includes(" " + t)) s += 3; else if (ln.includes(t)) s += 2; });
    if (!toks.length) s = { "Ir a": 9, Acción: 5, Sección: 4, Análisis: 4, Configuración: 3 }[it.g] || 0;
    if (it.g === "Replay" && toks.includes("replay")) s += 5;
    scored.push([s, -i, it]);
  });
  scored.sort((a, b) => b[0] - a[0] || b[1] - a[1]);
  return scored.slice(0, toks.length ? 40 : 24).map(x => x[2]);
}
function palRender() {
  const list = palFilter($("#palInput").value);
  palSel = Math.min(palSel, Math.max(0, list.length - 1));
  let lastG = null;
  $("#palList").innerHTML = list.length ? list.map((it, i) => {
    const head = it.g !== lastG ? `<div class="pal-g">${esc(it.g)}</div>` : ""; lastG = it.g;
    return `${head}<div class="pal-it${i === palSel ? " on" : ""}" role="option" aria-selected="${i === palSel}" data-i="${i}"><span>${esc(it.l)}</span>${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</div>`;
  }).join("") : `<div class="pal-none">Nada coincide. Prueba con «mirage», «granadas» o «apariencia».</div>`;
  $("#palList").querySelectorAll(".pal-it").forEach(el => {
    el.onclick = () => palRun(list[+el.dataset.i]);
    el.onmousemove = () => { if (palSel !== +el.dataset.i) { palSel = +el.dataset.i; $("#palList").querySelectorAll(".pal-it").forEach(x => x.classList.toggle("on", x === el)); } };
  });
  palRender.list = list;
  $("#palList").querySelector(".pal-it.on")?.scrollIntoView({ block: "nearest" });
}
function palRun(it) { if (!it) return; $("#palette").close(); setTimeout(() => it.run(), 30); }
async function openPalette() {
  const d = $("#palette");
  if (d.open) return;
  palItems = palBase(); palSel = 0; $("#palInput").value = "";
  d.showModal(); $("#palInput").focus(); palRender();
  if (!palMatches) {
    try {
      const [ms, rp] = await Promise.all([api("/api/matches"), api("/api/replay/matches")]);
      palMatches = ms.filter(m => m.status === "finished").slice(0, 60); palReplays = rp.slice(0, 20);
      if (d.open) { palItems = palBase(); palRender(); }
    } catch { }
  }
}
$("#palInput").addEventListener("input", () => { palSel = 0; palRender(); });
$("#palInput").addEventListener("keydown", e => {
  const n = (palRender.list || []).length;
  if (e.key === "ArrowDown") { e.preventDefault(); palSel = (palSel + 1) % Math.max(1, n); palRender(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); palSel = (palSel - 1 + n) % Math.max(1, n); palRender(); }
  else if (e.key === "Enter") { e.preventDefault(); palRun((palRender.list || [])[palSel]); }
});
$("#palette").addEventListener("click", e => { if (e.target === $("#palette")) $("#palette").close(); });
$("#btnPalette").onclick = openPalette;
addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); openPalette(); }
});
// La lista de partidas se renueva cuando cambian los datos
const _refreshOrig = refresh;
refresh = function () { palMatches = null; palReplays = null; cmpMatchList = null; return _refreshOrig.apply(this, arguments); };

// ============================================================ Arranque
loadStatsNew();
if (curView === "analysis") loadAnalysis();
