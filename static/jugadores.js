// Jugadores de la partida con su índice de sospecha (anillo: 0 % verde = limpio → 100 % rojo = baneado).
// Se usa en la tarjeta EN VIVO (desplegable) y en la tarjeta «Jugadores» de Estadísticas.
window.Jugadores = (() => {
  const E = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const N = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
  const color = p => `hsl(${Math.round(120 * (1 - p / 100))} 85% 48%)`;   // 0 verde · 50 ámbar · 100 rojo
  const label = p => p == null ? "Sin datos" : p >= 100 ? "Baneado" : p >= 60 ? "Muy sospechoso" : p >= 30 ? "Dudoso" : "Limpio";

  function ring(c) {
    const p = c?.pct, r = 17, L = 2 * Math.PI * r;
    const fill = p == null ? 0 : Math.max(p, 3) / 100 * L;    // con 0 % se ve un punto verde
    const col = p == null ? "var(--muted)" : color(p);
    return `<svg class="jg-ring${c && !c.full && p != null && p < 100 ? " thin" : ""}" viewBox="0 0 44 44" role="img" aria-label="${label(p)}${p != null ? ` ${p} %` : ""}">
      <circle cx="22" cy="22" r="${r}" class="jg-track"/>
      <circle cx="22" cy="22" r="${r}" class="jg-val" style="stroke:${col}" stroke-dasharray="${fill} ${L}" transform="rotate(-90 22 22)"/>
      <text x="22" y="22" dy=".36em" text-anchor="middle" style="fill:${col}">${p == null ? "?" : p}</text></svg>`;
  }

  // Nivel de FACEIT (colores de faceit.js / style.css) y vuestro historial en tus partidas con demo
  const fcCls = l => "fcl" + (!l ? 0 : l >= 10 ? 10 : l >= 8 ? 8 : l >= 4 ? 4 : l >= 2 ? 2 : 1);
  const EN = I18N.lang === "en", t = (es, en) => EN ? en : es;
  const fcBadge = f => f && f.level ? `<span class="fc-lv sm ${fcCls(f.level)}" title="FACEIT: ${t("nivel", "level")} ${f.level}${f.elo ? ` · ${N(f.elo)} ELO` : ""}${f.nickname ? ` · ${E(f.nickname)}` : ""}">${f.level}</span>` : "";
  const hist = h => {
    if (!h || !h.matches) return "";
    const bits = [h.with ? t(`${h.with} contigo (${h.with_w} V)`, `${h.with} with you (${h.with_w} W)`) : "",
      h.against ? t(`${h.against} contra ti (${h.against_w} V tuyas)`, `${h.against} against you (you won ${h.against_w})`) : ""].filter(Boolean).join(" · ");
    return `<span class="jg-hist" title="${t("Partidas tuyas con demo en las que ha salido", "Your matches with a demo where this player appeared")}">${h.matches === 1 ? t("Ya coincidisteis 1 vez", "Played together once before") : t(`Ya coincidisteis ${h.matches} veces`, `Played together ${h.matches} times before`)}: ${bits}</span>`;
  };

  // Cómo le va en el mapa de esta partida (FACEIT de por vida, Leetify de los últimos meses o tus demos)
  const MAPN = m => (m || "").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());
  const SRC = { faceit: t("FACEIT, de por vida", "FACEIT, lifetime"), leetify: t("Leetify, últimos meses", "Leetify, recent months"), demos: t("tus demos", "your demos") };
  const onMap = o => {
    if (!o || o.total < 5) return "";
    const tip = t(`Fuente: ${SRC[o.src] || o.src}. Ventaja estimada en este mapa: ${o.edge > 0 ? "+" : o.edge < 0 ? "−" : ""}${N(Math.abs(o.edge), 1)} puntos de % de victorias (lo que juega cada mapa y lo que gana en él, ajustado por el azar).`,
      `Source: ${SRC[o.src] || o.src}. Estimated edge on this map: ${o.edge > 0 ? "+" : o.edge < 0 ? "−" : ""}${N(Math.abs(o.edge), 1)} win % points (how much they play each map and how they do on it, adjusted for chance).`);
    const cls = o.edge >= 2 ? "strong" : o.edge <= -2 ? "weak" : "";
    const txt = !o.n ? t(`No juega ${MAPN(o.map)} (0 de ${N(o.total)} partidas)`, `Doesn't play ${MAPN(o.map)} (0 of ${N(o.total)} matches)`)
      : t(`En ${MAPN(o.map)}: ${N(o.n)} partidas (${o.share} %), gana el ${o.wr} % (su media, ${o.overall} %)`,
          `On ${MAPN(o.map)}: ${N(o.n)} matches (${o.share} %), wins ${o.wr} % (their average, ${o.overall} %)`);
    return `<span class="jg-hist jg-map ${cls}" title="${E(tip)}">${txt}</span>`;
  };

  // Lo medido en la demo de esta partida (comparado con todos los jugadores de tus demos) y botones a esos
  // momentos de la repetición 2D, siguiendo a ese jugador
  let curMatch = null;
  function demoBlock(p) {
    const d = p.demo; if (!d || !d.values) return "";
    const v = d.values, bits = [];
    // Cada dato en su <span> (así cada texto se traduce entero, sin los « · » de separación)
    if (v.ttd) bits.push(`<span>daño ${N(v.ttd.v)} ms tras ver al rival</span> <small>(tus demos: ${N(v.ttd.med)})</small>`);
    if (v.xhair) bits.push(`<span>mira a ${N(v.xhair.v, 1)}°</span> <small>(${N(v.xhair.med, 1)}°)</small>`);
    if (v.unseen) bits.push(`<span>${N(v.unseen.v)} % de impactos sin verlo</span> <small>(partida: ${N(v.unseen.lobby)} %)</small>`);
    if (v.smk) bits.push(`<span>${v.smk.v} bajas por humo</span>`);
    if (v.wb) bits.push(`<span>${v.wb.v} por pared</span>`);
    const chips = (d.chips || []).map(c => `<button class="chip jg-go" data-r="${c.r ?? 1}" data-t="${c.t ?? ""}" data-sid="${E(p.steamid)}" title="Ver en la repetición 2D siguiendo a este jugador">${c.r ? `<span translate="no">R${c.r} · </span>` : ""}${E(c.k)}</button>`).join("");
    return `<div class="jg-demo"><b>En la demo:</b> ${bits.join(" · ") || "—"}${chips ? `<div class="jg-chips">${chips}</div>` : ""}</div>`;
  }

  function row(p) {
    const c = p.check, l = c?.leetify;
    const name = E(p.name || c?.name || p.steamid);
    const prem = p.premier || l?.premier;
    // perfil privado (los guardados antes del 5 dic no traen el dato: se saca de los motivos)
    const priv = !p.is_me && !!c && (c.private ?? (c.reasons || []).includes("Perfil de Steam privado"));
    return `<li class="jg-row${p.is_me ? " me" : ""}${c?.pct >= 60 ? " hot" : ""}${priv ? " priv" : ""}">
      <button class="jg-main" ${p.is_me ? "disabled" : ""} aria-expanded="false">
        ${c?.avatar ? `<img class="jg-av" src="${E(c.avatar)}" alt="" loading="lazy">` : `<span class="jg-av"></span>`}
        <span class="jg-name"><span>${fcBadge(p.faceit)}${name}${p.is_me ? ` <small class="tag">tú</small>` : ""}${priv ? ` <small class="tag jg-priv">perfil privado</small>` : ""}</span>
          <small>${p.kills != null ? `${p.kills}/${p.deaths}/${p.assists}` : ""}${p.adr != null ? ` · ADR ${N(p.adr)}` : ""}${p.rating != null ? ` · rating ${N(p.rating, 2)}` : ""}${prem ? ` · Premier ${N(prem)}` : ""}${p.faceit && p.faceit.elo ? ` · FACEIT ${N(p.faceit.elo)} ELO` : ""}</small>${hist(p.history)}${p.is_me ? "" : onMap(p.on_map)}</span>
        ${p.is_me ? "" : `<span class="jg-lab" style="color:${c?.pct == null ? "var(--muted)" : color(c.pct)}">${c?.vac || c?.game_bans ? (c.pct >= 100 ? "Baneado" : "Baneo antiguo") : label(c?.pct)}</span>${ring(c)}`}
      </button>
      ${p.is_me || (!c && !p.demo) ? "" : `<div class="jg-more" hidden>
        <ul>${(c?.reasons || []).map(r => `<li>${E(r)}</li>`).join("")}</ul>
        ${l ? `<div class="jg-lee">Leetify · ${N(l.matches)} partidas · puntería ${N(l.aim)} · preaim ${N(l.preaim, 1)}° · reacción ${N(l.reaction)} ms · cabeza ${N(l.head)} %</div>` : ""}
        ${demoBlock(p)}
        <div class="jg-links"><a href="${E(c?.profile || `https://steamcommunity.com/profiles/${p.steamid}`)}" target="_blank" rel="noopener">Steam ↗</a>
          <a href="https://leetify.com/app/profile/${E(p.steamid)}" target="_blank" rel="noopener">Leetify ↗</a>
          <a href="https://csstats.gg/player/${E(p.steamid)}" target="_blank" rel="noopener">csstats ↗</a>
          <a href="https://cs2tracker.gg/stats/${E(p.steamid)}" target="_blank" rel="noopener">cs2tracker ↗</a>${p.faceit && p.faceit.url ? `
          <a href="${E(p.faceit.url)}" target="_blank" rel="noopener">FACEIT ↗</a>` : ""}</div>
      </div>`}
    </li>`;
  }

  // En vivo: tu equipo = tú + los compañeros que la cámara ha seguido al morir (GSI). El resto viene de Steam
  // («jugadores recientes»), que no apunta a todos: el 5 dic 2026 faltaron compañeros y también un rival.
  function liveCols(mine, rest) {
    const missing = Math.max(0, 10 - mine.length - rest.length);          // ni Steam ni GSI los tienen
    const mateGhost = Math.min(missing, 5 - mine.length);                 // huecos de tu equipo
    const rivalGhost = missing - mateGhost;                               // si tu equipo está completo, faltan rivales
    const mateInRest = Math.max(0, 5 - mine.length - mateGhost);          // compañeros aún mezclados con los rivales
    const ghost = (n, who, how) => Array.from({ length: n }, () => `<li class="jg-row jg-ghost"><span class="jg-av"></span><span class="jg-name">${who} que Steam no ha apuntado<small>${how}</small></span></li>`).join("");
    const ph = n => ghost(n, "Compañero", "sale cuando la cámara lo sigue al morir, o con la demo");
    return `<div class="jg-cols two">
      <section class="jg-team mine"><h3>Tu equipo <small class="muted">${mine.length} de 5</small></h3>
        <ul class="jg-list">${mine.map(row).join("")}${ph(mateGhost)}</ul></section>
      <section class="jg-team rival"><h3>Rivales <small class="muted">${mateInRest ? `${rest.length} · ${mateInRest === 1 ? "1 puede ser compañero tuyo" : mateInRest + " pueden ser compañeros tuyos"} (la cámara aún no los ha seguido)` : `${rest.length} de 5`}</small></h3>
        <ul class="jg-list">${rest.map(row).join("")}${ghost(rivalGhost, "Rival", "sale con la demo, al acabar la partida")}</ul></section>
    </div>`;
  }

  function render(el, d, note, head = "") {
    const ps = d.players || [];
    if (!ps.length) { el.innerHTML = `<div class="empty">Aún no hay jugadores: aparecen cuando se analiza la demo de una partida.</div>`; return; }
    const mine = ps.filter(p => p.my_team), rivals = ps.filter(p => !p.my_team);
    const m = d.match;
    curMatch = m?.id ?? null;
    el.innerHTML = `
      <div class="jg-head">${head}${note ? `<span class="muted">${E(note)}</span>` : ""}${d.warn ? `<span class="muted">⚠ ${E(d.warn)}</span>` : ""}
        ${m ? `<span class="muted">${E(typeof MAPS === "function" ? MAPS(m.map) : m.map)} · ${m.my_score}–${m.enemy_score}</span>` : ""}
        <button class="btn ghost sm jg-re" title="Vuelve a consultar Steam y Leetify (si no, se guarda 12 h)">Volver a comprobar</button></div>
      ${d.live ? liveCols(mine, rivals) : `<div class="jg-cols">
        <section><h3>Tu equipo</h3><ul class="jg-list">${mine.map(row).join("")}</ul></section>
        <section><h3>Rivales</h3><ul class="jg-list">${rivals.map(row).join("")}</ul></section>
      </div>`}
      <p class="jg-foot muted">Baneos: Steam Web API. Señales de juego (preaim, reacción, cabeza): Leetify, solo de quien está registrado; el anillo fino indica que solo hay datos de Steam. Con la demo, además: tiempo hasta el daño y mira (frente a todos los jugadores de tus demos), impactos a rivales que no tenía a la vista (frente a los otros 9 de la partida) y bajas a través de humo o pared. El porcentaje es un indicio, no una prueba.</p>`;
    el.querySelectorAll(".jg-main:not([disabled])").forEach(b => b.onclick = () => {
      const more = b.nextElementSibling; if (!more) return;
      more.hidden = !more.hidden; b.setAttribute("aria-expanded", String(!more.hidden));
    });
    el.querySelector(".jg-re").onclick = () => d.live ? loadLive(el, d.match?.id, true) : load(el, d.match?.id, note, true);
    el.querySelectorAll(".jg-go").forEach(b => b.onclick = e => {
      e.stopPropagation();
      if (window.Replay && curMatch) Replay.open(curMatch, +b.dataset.r || 1, { ...(b.dataset.t ? { tick: Math.max(0, +b.dataset.t - 128) } : {}), follow: b.dataset.sid, play: true });
    });
  }

  async function load(el, matchId, note, force) {
    if (!el.innerHTML.trim() || force) el.innerHTML = `<div class="empty">Consultando Steam y Leetify…</div>`;
    try {
      const q = new URLSearchParams(); if (matchId) q.set("match", matchId); if (force) q.set("force", "1");
      const d = await fetch("/api/jugadores?" + q).then(r => r.json());
      render(el, d, note);
      retryFaceit(el, d, () => load(el, matchId, note));
      return d;
    } catch { el.innerHTML = `<div class="empty">No se pudo consultar a los jugadores.</div>`; }
  }

  // Los niveles de FACEIT que faltan se buscan por detrás: se vuelve a pedir la lista unas pocas veces
  function retryFaceit(el, d, again) {
    const n = +(el.dataset.fcr || 0);
    if (!d || !(d.faceit_pending || d.map_pending)) { el.dataset.fcr = 0; return; }
    if (n >= 6) return;
    el.dataset.fcr = n + 1;
    setTimeout(again, 3500);
  }

  // Tarjeta EN VIVO: 1) la demo de esta partida, si ya está analizada (con equipos); 2) los «jugadores
  // recientes» de tu Steam, que CS2 apunta al entrar en la partida (sin equipos); 3) tu última partida.
  async function loadLive(el, liveId, force) {
    if (!el.innerHTML.trim() || force) el.innerHTML = `<div class="empty">Preguntando a Steam quién está en tu partida…</div>`;
    const d = await fetch("/api/jugadores?match=" + liveId).then(r => r.json()).catch(() => null);
    if (d?.players?.length) return render(el, d, "Esta partida");
    const v = await fetch(`/api/jugadores/vivo?match=${liveId}${force ? "&force=1" : ""}`).then(r => r.json()).catch(() => null);
    // Siempre la partida en curso, aunque Steam aún no haya apuntado a nadie. Antes se enseñaba la partida
    // anterior mientras tanto, y parecía que los nombres «se borraban» al llegar los de verdad (5 dic 2026)
    if (v?.players?.length) {
      const nadie = v.players.length < 2 ? "Steam aún no ha apuntado a nadie de esta partida (suele tardar 1–2 min). " : "";
      render(el, v, nadie + "Rivales: según tu Steam (jugadores recientes). Tu equipo: los que sigue la cámara al morir. Con la demo sale todo exacto.");
      return v;   // v.burst: la app lee Steam cada segundo (3 primeros minutos), la tarjeta refresca rápido
    }
    el.innerHTML = `<div class="empty">No pude preguntar a Steam por esta partida${v?.error ? ` (${E(v.error)})` : ""}. Se vuelve a intentar en 30 s.</div>`;
  }

  // Tarjeta «Jugadores» de Estadísticas: tu partida más reciente (o la que elijas de las 10 últimas),
  // en curso o acabada, tenga o no la demo
  let pick = null;   // null = siempre la más reciente
  const RES = I18N.lang === "es" ? { W: "V", L: "D", T: "E" } : { W: "W", L: "L", T: "D" };
  async function loadLatest(el, force) {
    if (!el.innerHTML.trim() || force) el.innerHTML = `<div class="empty">Consultando Steam y Leetify…</div>`;
    try {
      const q = new URLSearchParams(); if (pick) q.set("match", pick); if (force) q.set("force", "1");
      const [d, ms] = await Promise.all([fetch("/api/jugadores/ultima?" + q).then(r => r.json()),
        fetch("/api/jugadores/partidas").then(r => r.json()).catch(() => [])]);
      const map = s => typeof MAPS === "function" ? MAPS(s) : s;
      const when = s => new Date(s).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
      const sel = `<select class="jg-pick" aria-label="Partida que revisar">
        <option value=""${pick ? "" : " selected"}>La más reciente</option>
        ${ms.map(m => `<option value="${m.id}"${pick === m.id ? " selected" : ""}>${E(when(m.played_at))} · ${E(map(m.map))} · ${m.status === "live" ? "EN VIVO" : RES[m.result] || "…"} ${m.my_score}–${m.enemy_score}${m.has_players ? "" : " · sin demo"}</option>`).join("")}</select>`;
      const st = d.match?.status === "live" ? "Partida en curso. " : "";
      render(el, d, d.live ? st + "Sin demo: rivales según tu Steam y tu equipo con los que siguió la cámara al morir." : st, sel);
      el.querySelector(".jg-pick").onchange = e => { pick = +e.target.value || null; loadLatest(el); };
      const re = el.querySelector(".jg-re"); if (re) re.onclick = () => loadLatest(el, true);
      el.dataset.t = Date.now();
      el.dataset.fast = d.burst ? "1" : "";   // 3 primeros minutos de la partida: cada 3 s
      retryFaceit(el, d, () => loadLatest(el));
    } catch { el.innerHTML = `<div class="empty">No se pudo consultar a los jugadores.</div>`; }
  }

  return { load, loadLive, loadLatest, ring };
})();
