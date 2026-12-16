// Entrenador: errores por ronda, plan de entrenamiento semanal y economía ronda a ronda (cs2stats/coach.py)

const ERR_BIG = { entry_noflash: "SIN FLASH", untraded: "SIN CAMBIO", advantage: "CON VENTAJA", save: "SALVAR", teamflash: "TEAMFLASH", same_spot: "MISMO SITIO" };
let errData = null, errFilter = "all", errShow = 20;

function loadCoach() { loadErrors(); loadPlan(); loadEconomyRounds(); }

// ---------------------------------------------------------------- Errores por ronda
async function loadErrors() {
  const box = $("#anErr"); if (!box) return;
  try { errData = await api("/api/analysis/mistakes?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudieron repasar tus muertes.</div>`; return; }
  $("#anErrTag").textContent = `${errData.items.length} errores en ${errData.matches} partidas`;
  renderErrors();
}

// Un error como «momento» para la Replay y los clips 2D (mismo formato que Mejores momentos)
function errMoment(e) {
  return { ...e, kinds: [], tags: [e.label + (e.detail ? " · " + e.detail : "")], big: ERR_BIG[e.kind] || "ERROR",
           type: "err", kills: 0, weapons: [] };
}

function renderErrors() {
  const box = $("#anErr"), d = errData;
  if (!d.items.length) { box.innerHTML = `<div class="empty">No hay errores marcados en tus demos con estos filtros (o aún no hay demos analizadas).</div>`; return; }
  const items = d.items.filter(e => errFilter === "all" || e.kind === errFilter);
  const top = d.summary[0];
  box.innerHTML = `
    ${top ? `<div class="err-top"><b>Lo que más te cuesta: ${esc(top.label)}</b> <span class="muted">(${top.n} veces · ${String(top.per10).replace(".", ",")} cada 10 rondas)</span><p>${esc(top.tip)}</p></div>` : ""}
    <div class="err-sum">${d.summary.map(s => `<button class="err-k${errFilter === s.kind ? " on" : ""}" data-k="${s.kind}" title="${esc(s.tip)}">
        <b>${s.n}</b><span>${esc(s.label)}</span><small>${String(s.per10).replace(".", ",")} / 10 rondas</small></button>`).join("")}
      <button class="err-k${errFilter === "all" ? " on" : ""}" data-k="all"><b>${d.items.length}</b><span>Todos</span><small>${d.deaths} muertes en ${d.rounds} rondas</small></button></div>
    ${errFilter !== "all" ? `<p class="aim-note">${esc(d.kinds[errFilter].tip)}</p>` : ""}
    <div class="err-list">${items.slice(0, errShow).map(e => `<div class="err-it">
        <span class="err-badge ${e.kind}">${esc(ERR_BIG[e.kind] || "")}</span>
        <span class="err-txt"><b>${esc(MAPS(e.map))} · ronda ${e.round} <span class="side-${e.side}">${e.side || ""}</span></b>
          <small>${esc(e.label)}${e.detail ? " · " + esc(e.detail) : ""} · ${shortDate(e.played_at)} · ${e.score_line}</small></span>
        <button class="btn sm err-go" data-i="${d.items.indexOf(e)}" title="Abrir esta ronda en la Replay, 5 s antes">▶ Replay</button>
        <button class="btn sm err-clip" data-i="${d.items.indexOf(e)}" title="Crear un clip 2D de esta jugada (en Clips)">🎬 Clip</button></div>`).join("")}</div>
    ${items.length > errShow ? `<button class="linkbtn" id="errMore" style="margin-top:10px">Ver ${Math.min(20, items.length - errShow)} más (${items.length - errShow} restantes)</button>` : ""}
    <p class="aim-note">Cada muerte tuya se revisa con lo que guarda la demo: si alguien te cambió, cuántos quedabais vivos, si tu equipo tiró una flash antes, tu equipo y dónde moriste. «▶ Replay» abre la ronda 5 segundos antes; «🎬 Clip» crea el vídeo 2D de esa jugada.</p>`;
  box.querySelector(".err-sum").onclick = ev => { const b = ev.target.closest("[data-k]"); if (b) { errFilter = b.dataset.k; errShow = 20; renderErrors(); } };
  const more = $("#errMore"); if (more) more.onclick = () => { errShow += 20; renderErrors(); };
  box.querySelectorAll(".err-go").forEach(b => b.onclick = () => {
    const e = d.items[+b.dataset.i];
    window.Replay && Replay.open(e.match_id, e.round, { tick: e.tick, follow: true, play: true });
  });
  box.querySelectorAll(".err-clip").forEach(b => b.onclick = () => {
    const e = d.items[+b.dataset.i];
    if (typeof startClipJob !== "function") { toast("Los clips aún no están listos"); return; }
    goSection("clips-2d");
    setTimeout(() => startClipJob([errMoment(e)]), 400);
  });
}

// ---------------------------------------------------------------- Plan de entrenamiento semanal
const PLAN_KEY = w => "cs2fp.plan." + w;
async function loadPlan() {
  const box = $("#anPlan"); if (!box) return;
  let p;
  try { p = await api("/api/analysis/training?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudo preparar el plan.</div>`; return; }
  if (!p.ready) { box.innerHTML = `<div class="empty">Hace falta alguna demo analizada para saber tus puntos flojos.</div>`; return; }
  let done = {}; try { done = JSON.parse(localStorage.getItem(PLAN_KEY(p.week)) || "{}"); } catch { }
  const ids = p.days.flatMap((d, i) => d.tasks.map((t, j) => `${i}.${j}`));
  const draw = () => {
    const n = ids.filter(k => done[k]).length;
    $("#anPlanTag").textContent = `semana ${p.week.split("-W")[1]} · ${n} de ${ids.length} hechas`;
    box.innerHTML = `
      <div class="plan-top">
        <div class="plan-weak">${p.weak.map(w => `<div class="plan-ax"><span class="l">${esc(w.label)}</span><b>${w.score}</b><small>/100</small>${w.focus && w.focus !== w.label ? `<small class="muted plan-focus" title="La parte de tu puntería que peor llevas frente a la media de tu rango: los ejercicios van a ella">sobre todo: <span>${esc(w.focus)}</span></small>` : ""}</div>`).join("")}
          <p class="aim-note" style="margin:0">Tus 3 puntos más flojos frente a los jugadores de tus demos (de 0 a 100, como en «Tu nivel»).${p.mistakes.length ? ` Errores que más se repiten: ${p.mistakes.map(m => `${esc(m.label)} (${m.n})`).join(", ")}.` : ""}</p></div>
        <div class="plan-prog"><div class="plan-bar"><i style="width:${(100 * n / Math.max(1, ids.length)).toFixed(0)}%"></i></div>
          <small class="muted">${n} de ${ids.length} tareas · unos ${p.total_min} min en la semana</small></div>
      </div>
      <div class="plan-days">${p.days.map((d, i) => `<div class="plan-day${i === (new Date().getDay() + 6) % 7 ? " today" : ""}">
          <div class="plan-dh"><b>${d.day}</b><span class="chip">${esc(d.focus)}</span></div>
          ${d.tasks.map((t, j) => `<label class="plan-t${done[`${i}.${j}`] ? " ok" : ""}"><input type="checkbox" data-k="${i}.${j}"${done[`${i}.${j}`] ? " checked" : ""}>
            <span>${esc(t.text)}${t.min ? ` <small class="muted">· ${t.min} min</small>` : ""}${t.kind === "lineups" ? ` <a href="#lineups" class="linkbtn">Lineups</a>` : ""}</span></label>`).join("")}</div>`).join("")}</div>
      <p class="aim-note">El plan cambia solo cada semana según tus últimas demos. Los mapas de entrenamiento (Aim Botz, Fast Aim / Reflex Training y los de «prefire») son gratuitos en el Workshop de Steam de CS2. Las tareas «En partida» se cumplen jugando. Lo que marcas se guarda en este navegador.</p>`;
    box.querySelectorAll("input[data-k]").forEach(c => c.onchange = () => {
      if (c.checked) done[c.dataset.k] = 1; else delete done[c.dataset.k];
      try { localStorage.setItem(PLAN_KEY(p.week), JSON.stringify(done)); } catch { }
      draw();
    });
  };
  draw();
}

// ---------------------------------------------------------------- Economía ronda a ronda
let ecoMatch = null;
const ECO_COL = { pistol: "#9aa4b5", eco: "#e0464b", force: "#f0b54a", full: "#39d339" };
async function loadEconomyRounds() {
  const box = $("#anEco"); if (!box) return;
  let e;
  try { e = await api("/api/analysis/economy-rounds?" + qs() + (ecoMatch ? "&id=" + ecoMatch : "")); } catch { box.innerHTML = `<div class="empty">No se pudo analizar la economía.</div>`; return; }
  if (!e.matches.length) { box.innerHTML = `<div class="empty">Hace falta alguna demo analizada con la compra de cada ronda.</div>`; return; }
  const T = e.totals, M = e.match, L = e.labels;
  const money = v => (v || 0).toLocaleString(window.NUMLOC || "es-ES") + " $";
  $("#anEcoTag").textContent = `${T.n} partidas · ${T.rounds} rondas`;
  const chip = k => k ? `<span class="eco-c" style="--c:${ECO_COL[k]}">${L[k]}</span>` : "";
  box.innerHTML = `
    <div class="eco-tiles">
      <div class="eco-tile"><span class="l">Equipo perdido por partida</span><b>${money(T.lost_per_match)}</b><small>lo que valía tu equipo en las rondas perdidas en las que moriste</small></div>
      <div class="eco-tile"><span class="l">Rondas en las que convenía ahorrar</span><b>${T.should_save}</b><small>forzada perdida contra compra completa y sin compra completa en la siguiente</small></div>
      <div class="eco-tile"><span class="l">Forzadas ganadas</span><b>${T.force_rate != null ? T.force_rate + " %" : "—"}</b><small>${T.force_won} de ${T.force_n} rondas de tu equipo forzando</small></div>
      <div class="eco-tile"><span class="l">Compras descoordinadas</span><b>${T.desync + T.alone_buy}</b><small>${T.desync} sin comprar con tu equipo comprando · ${T.alone_buy} comprando tú solo</small></div>
    </div>
    <label class="eco-pick">Partida <select id="ecoSel">${e.matches.map(m => `<option value="${m.id}"${m.id === M.id ? " selected" : ""}>${esc(MAPS(m.map))} ${m.score_line} · ${shortDate(m.played_at)} · ${money(m.lost_equip)} perdidos${m.flags ? ` · ${m.flags} avisos` : ""}</option>`).join("")}</select></label>
    <div class="table-wrap"><table class="eco-t"><thead><tr><th>Ronda</th><th>Lado</th><th>Tu equipo</th><th>Rival</th><th class="n">Tu compra</th><th class="n">Media equipo</th><th class="n">Media rival</th><th>Resultado</th><th>Qué pasó</th></tr></thead><tbody>
      ${M.rounds.map(r => `<tr class="${r.flags.length ? "eco-flag" : ""}">
        <td>${r.num}</td><td class="side-${r.side}">${r.side || ""}</td><td>${chip(r.team)}</td><td>${chip(r.them)}</td>
        <td class="n">${money(r.my_equip)}</td><td class="n">${money(Math.round(r.team_equip || 0))}</td><td class="n">${money(Math.round(r.enemy_equip || 0))}</td>
        <td><span class="${r.won ? "up" : "down"}">${r.won ? "Ganada" : "Perdida"}</span>${r.died ? ' <small class="muted">· moriste</small>' : ""}</td>
        <td>${r.flags.map(f => `<span class="eco-w ${f.k}">${esc(f.t)}</span>`).join("") || '<span class="muted">—</span>'}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="aim-note">Tipo de compra por la media del equipo de cada bando al acabar la compra: eco por debajo de 1.500 $, forzada hasta 3.500 $ y completa por encima (como en Extras → Economía). La primera ronda de cada mitad es de pistolas.</p>`;
  $("#ecoSel").onchange = ev => { ecoMatch = +ev.target.value; loadEconomyRounds(); };
}

// Si la app se abre directamente en Análisis, analysis.js ya pidió los datos antes de cargar este archivo
if (location.hash === "#analisis") loadCoach();
