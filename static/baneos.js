// Tarjeta «Baneos» de Estadísticas: jugadores de tus partidas que Steam baneó después de jugar contigo.
// La app los vuelve a comprobar sola (nuevos cada 20 min, todos cada 6 h) y avisa con una notificación.
window.Baneos = (() => {
  const E = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const N = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
  const MAP = m => (m || "?").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());
  const day = s => s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "—";
  const RES = { W: "Victoria", L: "Derrota", T: "Empate" };
  function ago(s) {
    if (!s) return "nunca";
    const m = Math.round((Date.now() - new Date(s).getTime()) / 60000);
    return m < 1 ? "ahora mismo" : m < 60 ? `hace ${m} min` : m < 48 * 60 ? `hace ${Math.round(m / 60)} h` : `hace ${Math.round(m / 1440)} días`;
  }
  const kind = x => [x.vac ? `<span class="tag down">VAC${x.vac > 1 ? ` ×${x.vac}` : ""}</span>` : "",
    x.game ? `<span class="tag down" title="Baneo de juego: lo pone el propio juego (en CS2, Overwatch o el anti-trampas de Valve)">De juego${x.game > 1 ? ` ×${x.game}` : ""}</span>` : ""].join(" ");
  const side = t => t === 1 ? `<span class="tag">En tu equipo</span>` : t === 0 ? `<span class="tag down">Rival</span>` : "";

  function item(x) {
    const m = x.match, st = x.stats;
    const lines = [
      `<span>Baneado el ${day(x.ban_date)}, ${x.days_after === 0 ? "el mismo día" : x.days_after === 1 ? "1 día después" : `${N(x.days_after)} días después`}</span>`,
      `<span>${MAP(m.map)} · ${day(m.played_at)}</span>${m.result ? ` · <span class="res ${m.result}" style="padding:0 6px;border-radius:6px">${RES[m.result]}</span> ${m.my_score ?? ""}–${m.enemy_score ?? ""}` : ""}${m.premier_delta ? ` · <span>${m.premier_delta > 0 ? "+" : "−"}${N(Math.abs(m.premier_delta))} Premier</span>` : ""}`,
      st ? `<span>Sus números: ${st.kills}/${st.deaths}/${st.assists} · ADR ${N(st.adr, 0)}${st.rating != null ? ` · rating ${N(st.rating, 2)}` : ""}</span>` : "",
      x.together > 1 ? `<span>Coincidisteis ${x.together} veces antes del baneo</span>` : "",
      x.pct != null ? `<span>Antes del baneo, el índice de sospecha le daba un ${x.pct} %</span>` : "",
    ].filter(Boolean);
    return `<li class="jg-row hot"><div class="bn-row">
      ${x.avatar ? `<img class="jg-av" src="${E(x.avatar)}" alt="" loading="lazy">` : `<span class="jg-av"></span>`}
      <div class="bn-txt"><div class="bn-name"><b translate="no">${E(x.name)}</b> ${kind(x)} ${side(x.team)}${x.new_at ? ` <span class="tag" title="Detectado ${E(ago(x.new_at))}">Nuevo</span>` : ""}</div>
        ${lines.map(l => `<div class="bn-l">${l}</div>`).join("")}
        <div class="jg-links"><button class="btn ghost sm" data-match="${m.id}">Ver partida</button>${m.demo ? ` <button class="btn ghost sm" data-replay="${m.id}" data-sid="${E(x.steamid)}">Repetición 2D siguiéndole</button>` : ""}
          <a href="https://steamcommunity.com/profiles/${E(x.steamid)}" target="_blank" rel="noopener">Steam ↗</a></div>
      </div></div></li>`;
  }

  function rec(r) {
    if (!r.n) return "";
    return `${r.w} V · ${r.l} D${r.t ? ` · ${r.t} E` : ""}`;
  }

  function render(box, d) {
    if (!d.has_key) {
      box.innerHTML = `<p class="aim-note">Para vigilar los baneos hace falta tu clave de la Steam Web API (Configuración → Cuentas). Es la misma que usa la tarjeta Jugadores.</p>`;
      return;
    }
    const st = d.status || {};
    const head = `<div class="jg-head">
      <span class="muted"><span>${N(d.players)} jugadores vigilados en ${N(d.matches)} partidas</span> · <span>comprobado ${E(ago(d.last_check))}</span></span>
      <label class="switch" style="margin:0"><input type="checkbox" id="bnNotify" ${d.notify ? "checked" : ""}> Avisarme cuando baneen a alguien</label>
      <button class="btn ghost sm jg-re" id="bnCheck" ${st.running ? "disabled" : ""}>${st.running ? "Comprobando…" : "Comprobar ahora"}</button></div>
      ${st.error ? `<p class="aim-note" style="color:var(--bad)">${E(st.error)}</p>` : ""}`;
    const kpis = [
      ["Baneados después de jugar contigo", N(d.after), d.players ? `${N(d.rate, 1)} % de ${N(d.players)}` : ""],
      ["Partidas contra un tramposo", N(d.vs.n), [rec(d.vs), d.vs.premier_lost ? `−${N(d.vs.premier_lost)} Premier` : ""].filter(Boolean).join(" · ")],
      ["Con un tramposo en tu equipo", N(d.with.n), rec(d.with)],
      ["Días hasta el baneo", d.median_days == null ? "—" : N(d.median_days), d.median_days == null ? "" : "mediana"],
    ];
    const kp = `<div class="mini-kpis">${kpis.map(([l, v, s]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div>${s ? `<div class="l">${s}</div>` : ""}</div>`).join("")}</div>`;
    const list = d.items.length
      ? `<ul class="jg-list">${d.items.map(item).join("")}</ul>`
      : `<p class="aim-note">Ninguno de los ${N(d.players)} jugadores con los que has coincidido ha sido baneado después de jugar contigo. La app los vuelve a mirar cada 6 horas, y a los nuevos a los 20 minutos de su partida${d.notify ? "; si cae alguno, te llegará un aviso de Windows" : ""}.</p>`;
    const idx = d.index && d.after && d.index.hi + d.index.lo
      ? `<p class="aim-note">Índice de sospecha: <span>${d.index.hi === 1 ? "de 1 jugador marcado" : `de ${d.index.hi} jugadores marcados`} con un 50 % o más, ${d.index.hi_banned} ${d.index.hi_banned === 1 ? "baneado" : "baneados"}</span>; <span>de ${d.index.lo} por debajo, ${d.index.lo_banned}</span>.</p>` : "";
    const old = d.old && d.old.length ? `<details class="bn-old"><summary><span>${d.old.length} ya tenían un baneo antes de jugar contigo</span></summary>
      <p class="aim-note">Steam no dice de qué juego es cada baneo. Una cuenta con VAC en CS2 no puede jugar partidas con VAC, así que casi siempre son de otro juego o de hace años.</p>
      <ul class="bn-oldl">${d.old.map(x => `<li><b translate="no">${E(x.name)}</b> ${kind(x)} <span class="muted"><span>del ${day(x.ban_date)}</span> · <span>jugó ${x.team === 1 ? "contigo" : x.team === 0 ? "contra ti" : "en tu partida"} en ${MAP(x.match.map)} el ${day(x.match.played_at)}</span></span> <button class="btn ghost sm" data-match="${x.match.id}">Ver partida</button></li>`).join("")}</ul></details>` : "";
    const cs = d.csstats_flagged ? `<p class="aim-note">csstats.gg marca ${d.csstats_flagged} de tus partidas antiguas con un jugador baneado (salen con «VAC» en la lista de partidas). De esas no se sabe quién: no hay lista de jugadores sin su demo.</p>` : "";
    box.innerHTML = head + kp + list + idx + old + cs;
    box.querySelectorAll("[data-match]").forEach(b => b.onclick = () => window.openMatch && openMatch(+b.dataset.match));
    box.querySelectorAll("[data-replay]").forEach(b => b.onclick = () => window.Replay && Replay.open(+b.dataset.replay, 1, { follow: b.dataset.sid }));
    $("#bnNotify", box).onchange = e => fetch("/api/baneos/avisos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }) });
    $("#bnCheck", box).onclick = async e => {
      e.target.disabled = true; e.target.textContent = "Comprobando…";
      const r = await fetch("/api/baneos/comprobar", { method: "POST" }).then(r => r.json()).catch(() => null);
      if (r && r.summary) render(box, r.summary); else e.target.textContent = "Error";
    };
  }

  async function load(box) {
    if (!box) return;
    if (!box.innerHTML.trim()) box.innerHTML = `<div class="empty loading">Cargando…</div>`;
    const d = await fetch("/api/baneos").then(r => r.json()).catch(() => null);
    if (d) render(box, d); else box.innerHTML = `<div class="empty">No se pudo cargar</div>`;
  }

  const card = document.getElementById("baneosCard");
  if (card) {
    card.addEventListener("toggle", () => card.open && load($("#baneosBox")));
    if (card.open) load($("#baneosBox"));
  }
  return { load };
})();
