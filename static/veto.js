// Tarjeta «Veto» de Estadísticas: scouting de los rivales antes del veto (FACEIT) y plan de Premier con tu grupo.
// FACEIT: los rivales se ven en la sala, antes de banear. Premier: Steam no los apunta hasta que carga el mapa
// (medido: 1–4 s antes), así que el plan es con tu grupo y, al cargar el mapa, la lista de Jugadores dice cómo
// le va a cada uno en ese mapa.
window.Veto = (() => {
  const E = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const N = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
  const MAP = m => (m || "?").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());
  const sg = v => `${v > 0 ? "+" : v < 0 ? "−" : ""}${N(Math.abs(v), 1)}`;
  const SRC = { faceit: "FACEIT, de por vida", leetify: "Leetify, últimos meses", demos: "tus demos", "tus partidas": "tu historial" };
  const srcs = list => `(${list.map(s => `<span>${E(SRC[s] || s)}</span>`).join(", ")})`;
  const STATE = { VOTING: "veto en marcha", CONFIGURING: "preparando el servidor", READY: "lista", ONGOING: "en juego", CHECK_IN: "confirmando", FINISHED: "terminada" };

  function who(list, mp) {
    const top = list.filter(w => w.n).sort((a, b) => b.share - a.share).slice(0, 3);
    const none = list.filter(w => !w.n).length;
    return [top.map(w => `<span><b${w.name === "Tú" ? "" : ' translate="no"'}>${E(w.name)}</b> ${w.n === 1 ? "1 partida" : `${N(w.n)} partidas`} (${w.share} %)${w.wr != null && w.n >= 5 ? `, gana el ${w.wr} %` : ""}</span>`).join(" · "),
      none ? `<span>${none === 1 ? "1 no lo juega" : `${none} no lo juegan`}</span>` : ""].filter(Boolean).join(" · ");
  }

  function mapRows(maps, withRival) {
    const mx = Math.max(3, ...maps.map(m => Math.abs(m.rel)));
    const badge = m => m.advice === "elegir" ? `<span class="veto-b pick">${withRival ? "Dejar" : "Elegir"}</span>`
      : m.advice === "banear" ? `<span class="veto-b ban">Banear</span>`
      : m.advice === "mejor" ? `<span class="veto-b lean" title="El mejor para tu equipo, pero sin seguridad">mejor, sin seguridad</span>`
      : m.advice === "peor" ? `<span class="veto-b avoid" title="El peor para tu equipo, pero sin seguridad">peor, sin seguridad</span>` : "";
    return `<ol class="vt-list">${maps.map((m, i) => `<li class="vt-row">
      <div class="vt-h"><b>${E(MAP(m.map))}</b> ${badge(m)}
        <span class="vt-bar" title="${E(`${sg(m.rel)} puntos de % de victorias frente a la media de los mapas (seguridad de que es mejor que la media: ${m.p_better} %)`)}"><span class="vt-mid"></span><span class="vt-fill ${m.rel >= 0 ? "up" : "down"}" style="${m.rel >= 0 ? "left:50%" : `right:50%`};width:${(50 * Math.abs(m.rel) / mx).toFixed(1)}%"></span></span>
        <span class="vt-n ${m.rel >= 0 ? "up" : "down"}">${sg(m.rel)}</span></div>
      <div class="vt-d">${withRival ? `<span>Tu equipo ${sg(m.mine)} · rival ${sg(m.rival)}</span>` : `<span>Tu grupo ${sg(m.mine)}</span>`}
        ${withRival && m.rival_who.length ? `<div class="vt-who">Rivales: ${who(m.rival_who)}</div>` : ""}
        ${m.mine_who.length ? `<div class="vt-who">${withRival ? "Los tuyos" : "Tu grupo"}: ${who(m.mine_who)}</div>` : ""}</div></li>`).join("")}</ol>`;
  }

  function faceitBlock(f, notify) {
    if (!f || !f.active) {
      return `<div class="vt-sec"><h3>FACEIT</h3>
        <p class="aim-note">${f && f.reason ? `<span>${E(f.reason)}</span>. ` : ""}<span>No hay ninguna partida de FACEIT en curso. Al entrar en una sala, aquí verás a los rivales y el orden en que conviene banear, antes del veto.</span></p>
        <label class="switch"><input type="checkbox" id="vtNotify" ${notify ? "checked" : ""}> Avisarme al entrar en una sala de FACEIT (con CS2 abierto)</label></div>`;
    }
    const bans = f.maps.slice().reverse().filter(m => !f.picked.includes(m.map)).slice(0, Math.max(1, f.maps.length - 1)).map(m => MAP(m.map));
    return `<div class="vt-sec"><h3>FACEIT <small class="tag">${E(STATE[String(f.state).toUpperCase()] || f.state)}</small> ${f.url ? `<a href="${E(f.url)}" target="_blank" rel="noopener">Sala ↗</a>` : ""}</h3>
      <div class="vt-teams"><div><b>${E(f.team.name || "Tu equipo")}</b> ${f.team.players.map(p => `<span class="vt-p" translate="no">${E(p.name)}</span>`).join("")}</div>
        <div><b>${E(f.rival.name || "Rival")}</b> ${f.rival.players.map(p => `<span class="vt-p riv" translate="no">${E(p.name)}${p.level ? ` <small>${p.level}</small>` : ""}</span>`).join("")}</div></div>
      ${f.picked.length ? `<p class="vt-verdict"><span>Mapa elegido: <b>${E(f.picked.map(MAP).join(", "))}</b></span></p>`
        : `<p class="vt-verdict"><span>Orden para banear: <b>${E(bans.join(" → "))}</b></span></p>`}
      ${mapRows(f.maps, true)}
      <p class="aim-note"><span>Datos de ${f.known.mine} de los tuyos y ${f.known.rival} rivales</span> ${srcs(f.sources)}. <span>Cada número son puntos de % de victorias frente a la media de los mapas.</span> <span>Medido con 418 jugadores de tus partidas de FACEIT: de un mapa a otro, un jugador solo cambia de verdad unos 3 puntos, y gana algo más en los mapas que más juega (+2 puntos en sus favoritos, −2,5 en los que casi no juega).</span> <span>Por eso las diferencias son pequeñas: el veto ayuda, pero no decide la partida.</span></p></div>`;
  }

  function premierBlock(d) {
    const cands = d.mates || [], sel = new Set(d.selected || []);
    const chips = cands.length ? `<div class="vt-mates">${cands.map(c => `<label class="vt-mate"><input type="checkbox" value="${E(c.steamid)}" ${sel.has(c.steamid) ? "checked" : ""}> <span translate="no">${E(c.name)}</span> <small class="muted">${c.n} juntos</small></label>`).join("")}</div>` : "";
    const p = d.premier;
    return `<div class="vt-sec"><h3>Premier</h3>
      <p class="aim-note"><span>En Premier no se puede saber quién es el rival antes del veto: Steam apunta a los demás jugadores 1–4 segundos antes de que cargue el mapa, con el veto ya hecho (medido en 16 partidas tuyas).</span> <span>Al cargar el mapa, la tarjeta Jugadores dice cómo le va a cada uno en ese mapa.</span></p>
      ${cands.length ? `<p class="aim-note"><span>Si juegas con amigos, márcalos y el plan tendrá en cuenta sus mapas:</span></p>${chips}`
        : `<p class="aim-note"><span>No hay compañeros que se repitan en tus demos del último año: para ti solo, mira «Mapas y vetos».</span></p>`}
      ${p && p.maps && p.maps.length ? mapRows(p.maps, false) + `<p class="aim-note"><span>Datos de ${p.known} de ${p.players}</span> ${srcs(p.sources)}.${p.leetify_key ? "" : ` <span>Con la clave de Leetify (Configuración → Leetify) se usan sus partidas de Premier.</span>`}</p>` : ""}
    </div>`;
  }

  function render(box, d) {
    box.innerHTML = faceitBlock(d.faceit, d.notify) + premierBlock(d);
    const n = $("#vtNotify", box);
    if (n) n.onchange = e => fetch("/api/veto/avisos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }) });
    box.querySelectorAll(".vt-mate input").forEach(i => i.onchange = async () => {
      const ids = [...box.querySelectorAll(".vt-mate input:checked")].map(x => x.value).slice(0, 4);
      await fetch("/api/veto/grupo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ steamids: ids }) });
      load(box);
    });
    const tag = $("#vetoLiveTag");
    if (tag) tag.textContent = d.faceit && d.faceit.active ? "FACEIT: sala abierta" : "FACEIT antes del veto · Premier con tu grupo";
  }

  async function load(box, force) {
    if (!box || box._busy) return;
    box._busy = true;
    try {
      if (!box.innerHTML.trim()) box.innerHTML = `<div class="empty">Mirando FACEIT…</div>`;
      const d = await fetch("/api/veto" + (force ? "?force=1" : "")).then(r => r.json()).catch(() => null);
      if (d) { render(box, d); box.dataset.t = Date.now(); box.dataset.active = d.faceit && d.faceit.active ? "1" : ""; }
      else if (!box.querySelector(".vt-sec")) box.innerHTML = `<div class="empty">No se pudo cargar</div>`;
    } finally { box._busy = false; }
  }

  const card = document.getElementById("vetoLiveCard");
  if (card) {
    card.addEventListener("toggle", () => card.open && load($("#vetoLiveBox")));
    if (card.open) load($("#vetoLiveBox"));
    // Con la tarjeta a la vista: cada 15 s si hay sala de FACEIT, cada minuto si no
    setInterval(() => {
      const box = $("#vetoLiveBox");
      if (!card.open || document.hidden || $("#viewStats").hidden) return;
      if (Date.now() - (+box.dataset.t || 0) >= (box.dataset.active ? 15000 : 60000)) load(box);
    }, 5000);
  }
  return { load };
})();
