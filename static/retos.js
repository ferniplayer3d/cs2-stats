// Extras: «Retos de la semana» (cs2stats/retos.py) y «Tu mes en CS2» (cs2stats/mes.py).
window.Retos = (() => {
  const EN = !!(window.I18N && I18N.lang === "en"), LOC = EN ? "en-GB" : "es-ES";
  const t = (es, en) => EN ? en : es;     // frases con números: en los dos idiomas aquí mismo
  const n = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString(LOC, { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" });
  const dm = s => new Date(s).toLocaleDateString(LOC, { day: "numeric", month: "short" });
  const map = m => typeof MAPS === "function" ? MAPS(m) : m;
  const ICON = { wins: "🏆", matches: "🎮", kills: "💀", assists: "🤝", multi: "🔥", mvps: "⭐", clutch: "🧊", streak: "📈", maps: "🗺️",
    util: "💣", flash: "⚡", entry: "🚪", kills_match: "🎯", kd_match: "⚔️", adr_match: "💥", hs_match: "🧠" };

  // ---------------------------------------------------------------- Retos
  async function load() {
    const box = $("#retos"); if (!box) return;
    let d;
    try { d = await api("/api/retos"); } catch { box.innerHTML = `<div class="empty">No se pudieron cargar los retos.</div>`; return; }
    const end = new Date(d.ends); end.setDate(end.getDate() - 1);
    const left = d.left_hours >= 48 ? t(`quedan ${Math.floor(d.left_hours / 24)} días`, `${Math.floor(d.left_hours / 24)} days left`)
      : d.left_hours >= 1 ? t(`quedan ${d.left_hours} h`, `${d.left_hours} h left`) : t("acaba ya", "ending now");
    const done = d.items.filter(i => i.done).length;
    $("#retosTag").textContent = t(`${done} de ${d.items.length}`, `${done} of ${d.items.length}`) + ` · ${n(d.xp_done)} / ${n(d.xp_total)} XP`;
    const maxH = Math.max(1, ...d.history.map(h => h.done));
    box.innerHTML = `
      <div class="rt-head"><span>${t(`Semana del ${dm(d.week)} al ${dm(end)}`, `Week of ${dm(d.week)} to ${dm(end)}`)} · <b>${left}</b> · ${d.matches === 1 ? t("1 partida esta semana", "1 match this week") : t(`${d.matches} partidas esta semana`, `${d.matches} matches this week`)}</span>
        <span class="muted">Los retos cambian cada lunes. La XP va a la partida en la que cumples el reto.</span></div>
      <div class="rt-grid">${d.items.map(i => {
        const pct = Math.max(0, Math.min(100, 100 * i.value / i.goal));
        const val = Number.isInteger(i.goal) ? n(Math.min(i.value, i.goal)) : n(Math.min(i.value, i.goal), 2);
        return `<article class="rt-card d${i.diff}${i.done ? " done" : ""}">
          <div class="rt-top"><span class="rt-ico" aria-hidden="true">${ICON[i.id] || "🎯"}</span><span class="rt-diff">${i.diff_label}</span><span class="rt-xp">+${n(i.xp)} XP</span></div>
          <div class="rt-text">${esc(i.text.replace("{0}", Number.isInteger(i.goal) ? n(i.goal) : n(i.goal, 1)))}</div>
          <div class="rt-bar"><i style="width:${pct.toFixed(1)}%"></i></div>
          <div class="rt-foot">${i.done
            ? `<span class="up">✓ ${t("Hecho", "Done")}${i.done_at ? ` · ${dm(i.done_at.date)} · ${esc(map(i.done_at.map))}` : ""}</span>${i.done_at ? `<button class="btn sm ghost" data-mid="${i.done_at.match_id}">Ver partida</button>` : ""}`
            : `<span>${val} / ${Number.isInteger(i.goal) ? n(i.goal) : n(i.goal, 1)}</span>`}</div>
        </article>`;
      }).join("")}</div>
      <h3 class="sess-h">Semanas anteriores <small>retos cumplidos de 5</small></h3>
      <div class="rt-hist">${d.history.slice().reverse().map(h => `<div title="${t(`${h.matches} partidas`, `${h.matches} matches`)} · ${n(h.xp)} XP">
        <i style="height:${(100 * h.done / maxH).toFixed(0)}%"></i><b>${h.matches ? h.done : "–"}</b><small>${dm(h.week)}</small></div>`).join("")}</div>`;
    box.querySelectorAll("[data-mid]").forEach(b => b.onclick = () => typeof openMatch === "function" && openMatch(+b.dataset.mid));
  }

  // ---------------------------------------------------------------- Tu mes en CS2
  let month = null, last = null;
  const mName = m => { const [y, mm] = m.split("-"); const s = new Date(+y, +mm - 1, 1).toLocaleDateString(LOC, { month: "long", year: "numeric" }); return s.charAt(0).toUpperCase() + s.slice(1); };
  const TIER = ["🥉", "🥈", "🥇"];

  async function loadMes() {
    const box = $("#mes"); if (!box) return;
    let d;
    try { d = await api("/api/mes" + (month ? "?m=" + month : "")); } catch { box.innerHTML = `<div class="empty">No se pudo preparar el resumen.</div>`; return; }
    last = d; month = d.month;
    const sel = `<select id="mesPick" aria-label="Mes">${(d.months.length ? d.months : [{ month: d.month, matches: 0 }]).map(x => `<option value="${x.month}"${x.month === d.month ? " selected" : ""}>${mName(x.month)} · ${x.matches} ${x.matches === 1 ? t("partida", "match") : t("partidas", "matches")}</option>`).join("")}</select>`;
    if (!d.matches) {
      box.innerHTML = `<div class="ms-head">${sel}</div><div class="empty">No jugaste partidas ese mes.</div>`;
      $("#mesPick").onchange = e => { month = e.target.value; loadMes(); };
      return;
    }
    const K = d.kpis, b = d.best, P = d.premier, L = d.level, F = d.faceit;
    const lv = x => `${x.prestige ? `P${x.prestige} · ` : ""}${t("nivel", "level")} ${x.level}`;
    box.innerHTML = `
      <div class="ms-head">${sel}<button class="btn sm" id="mesPng">Guardar imagen</button>${window.Discord ? Discord.button("mesDc", "btn sm ghost") : ""}</div>
      <div class="fc-tiles ms-tiles">
        <div><small>Partidas</small><b>${n(d.matches)}</b><span>${K.wins} ${t("V", "W")} · ${K.losses} ${t("D", "L")}${K.ties ? ` · ${K.ties} ${t("E", "D")}` : ""} · ${K.days} ${K.days === 1 ? t("día", "day") : t("días", "days")}</span></div>
        <div><small>% de victorias</small><b>${n(K.winrate, 1)} %</b><span>${t("mejor racha", "best streak")}: ${d.best_streak}</span></div>
        <div><small>K/D</small><b class="${K.kd >= 1 ? "up" : "down"}">${n(K.kd, 2)}</b><span>${n(K.kills)} ${t("bajas", "kills")}</span></div>
        <div><small>ADR</small><b>${K.adr == null ? "—" : n(K.adr, 1)}</b><span>HS ${K.hs == null ? "—" : n(K.hs, 1) + " %"}</span></div>
        <div><small>Rating</small><b>${K.rating == null ? "—" : n(K.rating, 2)}</b><span>${n(K.mvps)} MVPs</span></div>
        <div><small>Multikills</small><b>${n(K.multi)}</b><span>ACE ${n(K.aces)}</span></div>
      </div>
      <div class="ms-hl">
        <div><small>Mejor partida</small><b>${esc(map(b.map))} ${b.my_score}–${b.enemy_score}</b><span>${b.kills}/${b.deaths}/${b.assists}${b.rating != null ? ` · rating ${n(b.rating, 2)}` : ""} · ${dm(b.played_at)}</span>
          <button class="btn sm ghost" data-mid="${b.id}">Ver partida</button></div>
        <div><small>Mapa más jugado</small><b>${esc(map(d.maps[0].map))}</b><span>${t(`${d.maps[0].matches} partidas · ${n(d.maps[0].winrate, 0)} % de victorias`, `${d.maps[0].matches} matches · ${n(d.maps[0].winrate, 0)}% wins`)}</span></div>
        ${d.best_map ? `<div><small>Tu mejor mapa</small><b>${esc(map(d.best_map.map))}</b><span>${t(`${n(d.best_map.winrate, 0)} % de victorias en ${d.best_map.matches}`, `${n(d.best_map.winrate, 0)}% wins in ${d.best_map.matches}`)}</span></div>` : ""}
        ${P ? `<div><small>Premier</small><b class="${P.delta > 0 ? "up" : P.delta < 0 ? "down" : ""}">${P.delta > 0 ? "+" : ""}${n(P.delta)}</b><span>${n(P.start)} → ${n(P.end)} · ${t("máximo", "peak")} ${n(P.peak)}</span></div>` : ""}
        ${F ? `<div><small>FACEIT</small><b>${F.matches} ${F.matches === 1 ? t("partida", "match") : t("partidas", "matches")}</b><span>${F.start != null && F.end != null ? `${n(F.start)} → ${n(F.end)} ELO` : t("ELO sin apuntar ese mes", "no ELO noted that month")}</span></div>` : ""}
        ${L ? `<div><small>Nivel de la app</small><b>+${n(L.xp)} XP</b><span>${lv(L.start)} → ${lv(L.end)}</span></div>` : ""}
        ${d.retos ? `<div><small>Retos semanales</small><b>${d.retos.done}</b><span>+${n(d.retos.xp)} XP</span></div>` : ""}
      </div>
      ${(d.logros || []).length ? `<h3 class="sess-h">Logros conseguidos <small>${d.logros.length}</small></h3>
        <div class="ms-logros">${d.logros.map(l => `<span title="${dm(l.date)}"><i aria-hidden="true">${l.secret ? "❔" : l.icon}</i> <b>${esc(l.name)}</b>${l.tier != null ? ` <i>${TIER[l.tier]}</i>` : ""}</span>`).join("")}</div>` : ""}`;
    $("#mesPick").onchange = e => { month = e.target.value; loadMes(); };
    box.querySelectorAll("[data-mid]").forEach(x => x.onclick = () => typeof openMatch === "function" && openMatch(+x.dataset.mid));
    $("#mesPng").onclick = png;
    const md = $("#mesDc"); if (md) md.onclick = () => cardToDiscord(`📅 ${mName(last.month)} en CS2`, png);
  }

  // Imagen 1200×630 con el mismo estilo que las otras tarjetas (analysis.js)
  function png() {
    const d = last; if (!d || !d.matches || typeof cardCanvas !== "function") return;
    const k = cardCanvas(), { g } = k, K = d.kpis;
    g.fillStyle = "#ffffff"; g.font = "800 46px 'Segoe UI', system-ui, sans-serif"; g.fillText(mName(d.month), 60, 145);
    g.fillStyle = "#c9bedb"; g.font = "600 21px 'Segoe UI', system-ui, sans-serif";
    g.fillText(t(`Tu mes en CS2 · ${d.matches} partidas en ${K.days} días`, `Your month in CS2 · ${d.matches} matches over ${K.days} days`), 60, 180);
    if (d.premier) {
      const t = typeof premierTier === "function" ? premierTier(d.premier.end) : { color: "#fff" };
      g.textAlign = "right"; g.fillStyle = "#c9bedb"; g.font = "700 18px 'Segoe UI', system-ui, sans-serif"; g.fillText("PREMIER", 1140, 64);
      g.fillStyle = t.color; g.font = "italic 800 50px 'Segoe UI', system-ui, sans-serif"; g.fillText(n(d.premier.end), 1140, 118);
      g.font = "700 20px 'Segoe UI', system-ui, sans-serif"; g.fillStyle = d.premier.delta >= 0 ? "#4ade80" : "#f87171";
      g.fillText(`${d.premier.delta >= 0 ? "+" : ""}${n(d.premier.delta)} ${t("este mes", "this month")}`, 1140, 146); g.textAlign = "left";
    }
    cardTiles(k, [
      [t("Partidas", "Matches"), n(d.matches), `${K.wins} ${t("V", "W")} · ${K.losses} ${t("D", "L")}`], [t("% Victorias", "Win %"), n(K.winrate, 1) + " %", t(`racha de ${d.best_streak}`, `best streak ${d.best_streak}`)],
      ["K/D", n(K.kd, 2), `${n(K.kills)} ${t("bajas", "kills")}`, K.kd >= 1 ? "#4ade80" : "#f87171"], ["ADR", K.adr == null ? "—" : n(K.adr, 1), K.hs == null ? "" : `HS ${n(K.hs, 1)} %`],
      [t("Mejor partida", "Best match"), `${d.best.my_score}–${d.best.enemy_score}`, `${map(d.best.map)} · ${d.best.kills} ${t("bajas", "kills")}`], [t("Mapa favorito", "Favourite map"), map(d.maps[0].map), `${d.maps[0].matches} ${t("partidas", "matches")}`],
      [t("Logros", "Achievements"), n((d.logros || []).length), d.retos ? t(`${d.retos.done} retos semanales`, `${d.retos.done} weekly challenges`) : ""], [t("Nivel", "Level"), d.level ? `${d.level.end.level}` : "—", d.level ? `+${n(d.level.xp)} XP` : ""],
    ], 215);
    g.fillStyle = "#8d82a0"; g.font = "17px 'Segoe UI', system-ui, sans-serif"; g.fillText(t("Generado con CS2 STATS", "Made with CS2 STATS"), 60, 585);
    cardDownload(k.c, `cs2-mes-${d.month}.png`);
  }

  // Si la app se abre ya en Extras, app.js llama a loadExtras antes de que exista este archivo
  if (location.hash === "#extras") setTimeout(() => { load(); loadMes(); }, 0);
  return { load, loadMes };
})();
