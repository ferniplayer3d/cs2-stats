// Pestaña Logros: tarjetas por categoría con sus niveles (bronce, plata, oro), el progreso y dónde los
// conseguiste. Los calcula cs2stats/logros.py con las partidas de la cuenta elegida.
(() => {
  const TIER = ["bronce", "plata", "oro"];
  const TIER_LBL = ["Bronce", "Plata", "Oro"];
  let data = null, filt = "all", seenTimer = 0;

  const num = (v, metric) => metric === "best_rating"
    ? Number(v).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : Number(v).toLocaleString("es-ES", { maximumFractionDigits: 1 });
  const day = s => s ? new Date(s).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" }) : "";
  const mapName = m => (m || "").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());

  function card(it, isNew) {
    const lvl = it.level, done = lvl === it.tiers.length;
    const hidden = it.secret && !lvl;
    const next = it.tiers[Math.min(lvl, it.tiers.length - 1)];
    const goal = it.tiered ? next.goal : it.tiers[0].goal;
    const desc = hidden ? "Logro secreto: sigue jugando para descubrirlo" : it.desc.replace("{0}", num(goal, it.metric));
    const medal = !lvl ? "none" : it.tiered ? TIER[lvl - 1] : "oro";
    const last = [...it.tiers].reverse().find(t => t.got);
    const g = last && last.got;
    const showBar = !hidden && !done && (it.tiered || goal > 1) && it.metric !== "clutch_vs";
    const pct = showBar ? Math.max(0, Math.min(100, 100 * it.value / goal)) : 0;
    const go = g && g.replay && g.round
      ? `<button class="btn sm lg-go" data-mid="${g.match_id}" data-r="${g.round}" title="Abrir esa ronda en Replay">▶ Ronda ${g.round}</button>`
      : g ? `<button class="btn sm ghost lg-match" data-mid="${g.match_id}" title="Ver el detalle de la partida">Ver partida</button>` : "";
    return `<article class="lg-card ${medal}${isNew ? " new" : ""}${hidden ? " secret" : ""}" data-cat="${it.cat}" data-got="${lvl ? 1 : 0}">
      <div class="lg-ico" aria-hidden="true">${hidden ? "❔" : it.icon}</div>
      <div class="lg-body">
        <div class="lg-name">${hidden ? "???" : esc(it.name)}${isNew ? ` <em class="lg-new">Nuevo</em>` : ""}</div>
        <div class="lg-desc">${esc(desc)}</div>
        ${it.tiered && !hidden ? `<div class="lg-tiers">${it.tiers.map((t, i) => `<span class="lg-tier ${TIER[i]}${t.got ? " on" : ""}" title="${TIER_LBL[i]}: ${num(t.goal, it.metric)}${t.got ? " · " + day(t.got.date) : ""}">${num(t.goal, it.metric)}</span>`).join("")}</div>` : ""}
        ${showBar ? `<div class="lg-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${goal}" aria-valuenow="${it.value}"><i style="width:${pct.toFixed(1)}%"></i></div>
          <div class="lg-prog">${num(it.value, it.metric)} / ${num(goal, it.metric)}</div>` : ""}
        ${g ? `<div class="lg-when"><span>${done || !it.tiered ? "Conseguido" : TIER_LBL[lvl - 1]} el ${day(g.date)}${g.map ? " · " + esc(mapName(g.map)) : ""}</span>${go}</div>` : ""}
      </div>
    </article>`;
  }

  function render() {
    const box = $("#logrosBody");
    if (!data) return;
    const s = data.summary, news = new Set((data.new || []).map(k => k.split(":")[0]));
    const medals = [0, 0, 0];
    data.items.forEach(it => it.tiers.forEach((t, i) => { if (t.got && it.tiered) medals[i]++; }));
    const singles = data.items.filter(it => !it.tiered && it.level).length;
    const pct = s.total ? 100 * s.got / s.total : 0;
    const show = it => filt === "all" || (filt === "got" ? it.level > 0 : filt === "todo" ? it.level < it.tiers.length : it.cat === filt);
    box.innerHTML = `
      <section class="card lg-head">
        <div class="lg-ring" style="--p:${pct.toFixed(1)}"><b>${Math.round(pct)} %</b><small>completado</small></div>
        <div class="lg-sum">
          <div class="lg-big"><b>${s.got}</b> de ${s.total} niveles</div>
          <div class="lg-pts">${s.points.toLocaleString(window.NUMLOC || "es-ES")} / ${s.max_points.toLocaleString(window.NUMLOC || "es-ES")} puntos</div>
          <div class="lg-medals"><span class="bronce">🥉 ${medals[0]}</span><span class="plata">🥈 ${medals[1]}</span><span class="oro">🥇 ${medals[2]}</span><span>🏅 ${singles} únicos</span></div>
          <p class="aim-note">Con tus ${s.matches.toLocaleString(window.NUMLOC || "es-ES")} partidas (${s.demo_matches} con demo). Los clutches y las jugadas especiales solo salen de las partidas con demo: cuantas más demos tengas, más podrás desbloquear.</p>
        </div>
        <label class="switch lg-notify"><input type="checkbox" id="lgNotify" ${data.notify ? "checked" : ""}> Avisarme con una notificación de Windows al conseguir uno</label>
      </section>
      <div class="lg-filters" role="toolbar" aria-label="Filtrar logros">
        ${[["all", "Todos"], ["got", "Conseguidos"], ["todo", "Pendientes"], ...data.cats.map(c => [c.id, c.name])]
          .map(([k, l]) => `<button class="lg-chip${filt === k ? " on" : ""}" data-f="${k}">${esc(l)}</button>`).join("")}
      </div>
      ${data.cats.map(c => {
        const its = data.items.filter(it => it.cat === c.id);
        const vis = its.filter(show);
        if (!vis.length) return "";
        const got = its.reduce((a, it) => a + it.tiers.filter(t => t.got).length, 0), tot = its.reduce((a, it) => a + it.tiers.length, 0);
        return `<section class="card lg-cat">
          <h2>${esc(c.name)} <small class="tag">${esc(c.note)}</small><span class="lg-count">${got}/${tot}</span></h2>
          <div class="lg-grid">${vis.map(it => card(it, news.has(it.id))).join("")}</div>
        </section>`;
      }).join("") || `<div class="card empty">No hay logros con este filtro.</div>`}`;
    box.querySelectorAll(".lg-chip").forEach(b => b.onclick = () => { filt = b.dataset.f; render(); });
    box.querySelectorAll(".lg-go").forEach(b => b.onclick = () => window.Replay && Replay.open(+b.dataset.mid, +b.dataset.r, { follow: true }));
    box.querySelectorAll(".lg-match").forEach(b => b.onclick = () => typeof openMatch === "function" && openMatch(+b.dataset.mid));
    $("#lgNotify").onchange = e => fetch("/api/achievements", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ notify: e.target.checked }) })
      .then(() => toast(e.target.checked ? "Te avisaré al conseguir un logro" : "Sin avisos de logros"));
  }

  async function load() {
    const box = $("#logrosBody");
    if (!data) box.innerHTML = `<div class="card empty loading">Calculando tus logros…</div>`;
    try { data = await api("/api/achievements"); } catch { box.innerHTML = `<div class="card empty">No se pudieron calcular los logros.</div>`; return; }
    render();
    // Lo nuevo se da por visto al abrir la pestaña (la etiqueta «Nuevo» se queda hasta salir)
    clearTimeout(seenTimer);
    if ((data.new || []).length) seenTimer = setTimeout(() => {
      fetch("/api/achievements", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ seen: true }) });
      setBadge(0);
    }, 1500);
  }

  function setBadge(n) {
    const b = $("#logrosBadge"); if (!b) return;
    b.hidden = !n; b.textContent = n > 9 ? "9+" : n;
  }

  window.loadLogros = load;
  window.setLogrosBadge = setBadge;
  if (location.hash === "#logros") load();   // si la app se abre ya en Logros (app.js carga antes)
})();
