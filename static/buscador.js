"use strict";
// =====================================================================
// Buscador de jugadas (Análisis): todas las rondas de tus demos, filtradas por tipo (ACE, 4K, clutch…),
// detalle (a la cabeza, a través de humo, defusa ninja, remontada…), arma, lado, economía y resultado.
// De ti, de tus compañeros o de los rivales. Cada jugada se abre en la Replay siguiendo a ese jugador o se
// graba como clip 2D o 3D; marcando varias se hace un montaje.
// Usa app.js ($, api, esc, MAPS, toast), analysis.js (shortDate, resWord, goSection) y clips.js.
// =====================================================================
const BS_WHO = [["me", "Tú"], ["mate", "Compañeros"], ["enemy", "Rivales"], ["all", "Todos"]];
const BS_TIPO = [["", "Todas"], ["ace", "ACE"], ["4k", "4K"], ["3k+", "3K o más"], ["2k+", "2K o más"],
  ["clutch", "Clutch ganado"], ["clutch_lost", "Clutch perdido"], ["opening", "Primera baja"], ["opening_lost", "Primer muerto"]];
const BS_DET = [["hs", "Todo a la cabeza"], ["fast", "Rápidas"], ["smoke", "A través de humo"], ["wall", "A través de pared"],
  ["long", "Desde lejos"], ["knife", "Cuchillo"], ["zeus", "Zeus"], ["postplant", "Con la bomba puesta"], ["retake", "Retake"],
  ["defuse", "Desactivó la bomba"], ["ninja", "Defusa ninja"], ["eco_win", "Ganada en eco"], ["comeback", "Remontada"], ["nota", "📝 Con nota tuya"],
  ["pistol", "Ronda de pistolas"]];
const BS_CAT = [["cat:rifle", "Rifles"], ["cat:sniper", "Francotirador"], ["cat:pistol", "Pistolas"], ["cat:smg", "Subfusiles"],
  ["cat:heavy", "Escopetas y ametralladoras"], ["cat:knife", "Cuchillo"], ["cat:grenade", "Granadas"]];
const BS_ECON = { pistol: "Pistolas", eco: "Eco", force: "Media compra", full: "Compra completa" };
const BS_KEY = "cs2.buscador";
const BS = Object.assign({ who: "me", tipo: "", det: [], weapon: "", side: "", econ: "", res: "", q: "", sort: "best" },
  (() => { try { return JSON.parse(localStorage.getItem(BS_KEY) || "{}"); } catch { return {}; } })(),
  { mid: null, midLabel: "", show: 24 });
let bsData = null, bsSel = new Map(), bsSeq = 0;

function bsSave() {
  const { who, tipo, det, weapon, side, econ, res, q, sort } = BS;
  localStorage.setItem(BS_KEY, JSON.stringify({ who, tipo, det, weapon, side, econ, res, q, sort }));
}
function bsQuery() {
  const p = new URLSearchParams(BS.mid ? "" : qs());
  for (const k of ["who", "tipo", "weapon", "side", "econ", "res", "sort"]) if (BS[k]) p.set(k, BS[k]);
  if (BS.q && BS.who !== "me") p.set("q", BS.q);
  if (BS.det.length) p.set("det", BS.det.join(","));
  if (BS.mid) p.set("mid", BS.mid);
  p.set("limit", BS.show);
  return p.toString();
}

async function loadBuscador() {
  const box = $("#bsBox"); if (!box) return;
  const seq = ++bsSeq;
  let d;
  try { d = await api("/api/jugadas?" + bsQuery()); } catch { box.innerHTML = `<div class="empty">No se pudo buscar.</div>`; return; }
  if (seq !== bsSeq) return;   // llegó tarde: ya se pidió otra búsqueda
  bsData = d;
  $("#bsTag").textContent = d.matches ? `${d.total} jugada${d.total === 1 ? "" : "s"} · ${d.matches} partida${d.matches === 1 ? "" : "s"} con demo` : "tus demos";
  renderBuscador();
  if (d.building) setTimeout(() => { if (seq === bsSeq) loadBuscador(); }, 2500);   // aún se están indexando partidas
}

// Abrir el buscador ya filtrado (desde el detalle de una partida, Mejores momentos o Ctrl+K)
function openBuscador(opts = {}) {
  if (opts.mid) { BS.mid = opts.mid; BS.midLabel = opts.label || ""; BS.who = opts.who || "all"; BS.tipo = ""; BS.det = []; BS.weapon = ""; }
  if (opts.tipo != null) BS.tipo = opts.tipo;
  if (opts.det) BS.det = opts.det;
  if (opts.who) BS.who = opts.who;
  BS.show = 24;
  goSection("an-buscador");
  loadBuscador();
}

function bsCard(h, i) {
  const cls = h.kinds.includes("ace") ? "ace" : h.kinds.includes("clutch") ? "clutch" : h.kinds.includes("clutch_lost") || h.kinds.includes("opening_lost") ? "lost" : "";
  const key = `${h.match_id}:${h.round}:${h.sid}`, on = bsSel.has(key);
  const who = h.me ? "" : `<span class="bs-who ${h.who}" translate="no">${esc(h.name || "?")}</span>`;
  const econ = h.econ ? `<span class="muted" title="Compra de su equipo esa ronda">${esc(BS_ECON[h.econ] || "")}</span>` : "";
  return `<div class="mom bs-it ${cls}${on ? " sel" : ""}" data-i="${i}">
    <label class="bs-ck" title="Elegir para un montaje"><input type="checkbox" data-k="${esc(key)}" ${on ? "checked" : ""}><span></span></label>
    <div class="mom-big">${esc(h.big)}</div>
    <div class="mom-body">
      <div class="mom-t">${who}${esc(MAPS(h.map))} · ronda ${h.round} <span class="side-${h.side}">${h.side || ""}</span>
        <span class="bs-res ${h.won ? "up" : "down"}">${h.won ? "ganada" : "perdida"}</span></div>
      <div class="mom-tags">${h.tags.map(t => `<span class="chip imp">${esc(t)}</span>`).join("")}</div>
      ${h.note ? `<div class="bs-note" title="Lo que marcaste en la Replay en esta ronda">📝 ${h.note.text ? esc(h.note.text) : `${h.note.n} dibujo${h.note.n > 1 ? "s" : ""} en la Replay`}</div>` : ""}
      <div class="mom-w">${h.weapons.map(w => wIcon(w)).join("")}<span class="muted">${shortDate(h.played_at)} · ${h.score_line} ${resWord(h.result).toLowerCase()}${h.econ ? " · " : ""}</span>${econ}</div>
      <div class="bs-go">
        <button class="btn sm" data-a="rp" title="Abrir esta ronda en la Replay siguiendo a ${h.me ? "tu jugador" : "este jugador"}">▶ Replay</button>
        <button class="btn sm ghost" data-a="2d" title="Crear el clip 2D">🎬 Clip 2D</button>
        <button class="btn sm ghost" data-a="3d" title="Grabarlo con CS2 y OBS">🎥 Clip 3D</button>
      </div>
    </div>
  </div>`;
}

function bsSeg(id, opts, cur, counts) {
  return `<div class="seg sm" id="${id}">${opts.map(([k, l]) => {
    const n = counts ? counts[k] : null;
    if (counts && k && !n && k !== cur) return "";
    return `<button data-k="${k}"${k === cur ? ' class="on"' : ""}>${l}${n != null && k ? ` <small>${n}</small>` : ""}</button>`;
  }).join("")}</div>`;
}

function renderBuscador() {
  const box = $("#bsBox"), d = bsData; if (!box || !d) return;
  if (!d.matches) { box.innerHTML = `<div class="empty${d.building ? " loading" : ""}">${d.building ? "Preparando el índice de jugadas de tus demos…" : "Necesitas partidas con demo. La app las descarga sola al cerrar CS2."}</div>`; return; }
  const c = d.counts || {};
  const wopts = [["", "Todas las armas"], ...BS_CAT, ...d.weapons.filter(([w]) => w).map(([w, n]) => [w, `${WNAME(w)} (${n})`])];
  if (BS.weapon && !wopts.some(([k]) => k === BS.weapon)) wopts.push([BS.weapon, WNAME(BS.weapon)]);
  const sel = (id, opts, cur, label) => `<label class="bs-sel"><span>${label}</span><select id="${id}">${opts.map(([k, l]) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  box.innerHTML = `
    <div class="bs-bar">
      ${bsSeg("bsWho", BS_WHO, BS.who)}
      ${BS.who !== "me" ? `<input id="bsQ" class="bs-q" type="search" placeholder="Nombre del jugador" value="${esc(BS.q)}">` : ""}
      ${BS.mid ? `<span class="chip imp bs-mid">Partida: ${esc(BS.midLabel || "#" + BS.mid)} <button class="linkbtn" id="bsMidX" title="Buscar en todas">✕</button></span>` : ""}
      <span class="grow"></span>
      ${bsSeg("bsSort", [["best", "Mejores"], ["recent", "Recientes"]], BS.sort)}
    </div>
    <div class="bs-row"><span class="bs-lab">Tipo</span>${bsSeg("bsTipo", BS_TIPO, BS.tipo, c)}</div>
    <div class="bs-row"><span class="bs-lab">Detalle</span><div class="bs-dets" id="bsDet">${BS_DET.filter(([k]) => c[k] || BS.det.includes(k)).map(([k, l]) =>
      `<button class="chip bs-det${BS.det.includes(k) ? " on" : ""}" data-k="${k}">${l} <small>${c[k] || 0}</small></button>`).join("") || `<span class="muted">—</span>`}</div></div>
    <div class="bs-row bs-sels">
      ${sel("bsWeapon", wopts, BS.weapon, "Arma")}
      ${sel("bsSide", [["", "Los dos"], ["CT", "CT"], ["T", "T"]], BS.side, "Lado")}
      ${sel("bsEcon", [["", "Cualquiera"], ...Object.entries(BS_ECON)], BS.econ, "Compra")}
      ${sel("bsRes", [["", "Ganada o perdida"], ["won", "Ganada"], ["lost", "Perdida"]], BS.res, "Ronda")}
      ${BS.tipo || BS.det.length || BS.weapon || BS.side || BS.econ || BS.res ? `<button class="linkbtn" id="bsReset">Quitar filtros</button>` : ""}
    </div>
    ${d.items.length ? `<div class="mom-grid bs-grid">${d.items.map(bsCard).join("")}</div>`
      : `<div class="empty">Ninguna jugada con estos filtros${BS.mid ? " en esta partida" : ""}.</div>`}
    ${d.total > d.items.length ? `<button class="linkbtn" id="bsMore" style="margin-top:10px">Ver ${Math.min(24, d.total - d.items.length)} más (${d.total - d.items.length} restantes)</button>` : ""}
    <div class="bs-selbar" id="bsSelBar" ${bsSel.size ? "" : "hidden"}></div>
    <p class="aim-note">Cada jugada es lo que hizo un jugador en una ronda. «Mejores» ordena como Mejores momentos (bajas, clutch, cabeza, humo, cuchillo, defusa ninja…). La compra es la media de su equipo: eco por debajo de 1.500, media compra hasta 3.500. «Con la bomba puesta», «Retake» y las defusas salen de la repetición 2D de la partida. Marca varias para hacer un montaje.</p>`;
  bsSelBar();
  const seg = (id, key) => $(id).onclick = e => { const b = e.target.closest("button"); if (!b) return; BS[key] = b.dataset.k; BS.show = 24; bsSave(); loadBuscador(); };
  seg("#bsWho", "who"); seg("#bsTipo", "tipo"); seg("#bsSort", "sort");
  $("#bsDet").onclick = e => { const b = e.target.closest("button"); if (!b) return; const k = b.dataset.k;
    BS.det = BS.det.includes(k) ? BS.det.filter(x => x !== k) : [...BS.det, k]; BS.show = 24; bsSave(); loadBuscador(); };
  for (const [id, key] of [["#bsWeapon", "weapon"], ["#bsSide", "side"], ["#bsEcon", "econ"], ["#bsRes", "res"]])
    $(id).onchange = e => { BS[key] = e.target.value; BS.show = 24; bsSave(); loadBuscador(); };
  const q = $("#bsQ"); if (q) { let tm; q.oninput = () => { clearTimeout(tm); tm = setTimeout(() => { BS.q = q.value.trim(); bsSave(); loadBuscador(); }, 300); }; }
  const mx = $("#bsMidX"); if (mx) mx.onclick = () => { BS.mid = null; BS.midLabel = ""; loadBuscador(); };
  const rs = $("#bsReset"); if (rs) rs.onclick = () => { Object.assign(BS, { tipo: "", det: [], weapon: "", side: "", econ: "", res: "" }); bsSave(); loadBuscador(); };
  const more = $("#bsMore"); if (more) more.onclick = () => { BS.show += 24; loadBuscador(); };
  box.querySelectorAll(".bs-it").forEach(el => {
    const h = d.items[+el.dataset.i];
    el.querySelector("input").onchange = e => {
      const k = e.target.dataset.k;
      if (e.target.checked) bsSel.set(k, h); else bsSel.delete(k);
      el.classList.toggle("sel", e.target.checked); bsSelBar();
    };
    el.querySelectorAll("[data-a]").forEach(b => b.onclick = () => bsPlay([h], b.dataset.a));
  });
}

function bsPlay(list, a) {
  if (!list.length) return;
  if (a === "rp") { const h = list[0]; window.Replay && Replay.open(h.match_id, h.round, { tick: h.tick, follow: h.me ? true : h.sid, play: true }); return; }
  goSection(a === "2d" ? "clips-2d" : "clips-3d");
  setTimeout(() => { if (a === "2d") startClipJob(list); else startClip3D(list); }, 600);
}

function bsSelBar() {
  const bar = $("#bsSelBar"); if (!bar) return;
  bar.hidden = !bsSel.size;
  if (!bsSel.size) return;
  const n = bsSel.size, maps = new Set([...bsSel.values()].map(h => h.match_id)).size;
  bar.innerHTML = `<b>${n} jugada${n > 1 ? "s" : ""}</b> <span class="muted">de ${maps} partida${maps > 1 ? "s" : ""}</span>
    <span class="grow"></span>
    <button class="btn sm" id="bsM2">🎬 Montaje 2D</button><button class="btn sm" id="bsM3">🎥 Montaje 3D</button>
    <button class="btn sm ghost" id="bsMX">Quitar</button>`;
  // el montaje va en orden de partida y ronda (como se jugaron)
  const list = () => [...bsSel.values()].sort((a, b) => (a.played_at || "").localeCompare(b.played_at || "") || a.round - b.round);
  $("#bsM2").onclick = () => bsPlay(list(), "2d");
  $("#bsM3").onclick = () => bsPlay(list(), "3d");
  $("#bsMX").onclick = () => { bsSel.clear(); renderBuscador(); };
}

// Nombre de un arma a partir de su nombre interno (ak47 → AK-47)
const WNAME = w => ({ ak47: "AK-47", m4a1: "M4A4", m4a1_silencer: "M4A1-S", awp: "AWP", deagle: "Desert Eagle", usp_silencer: "USP-S",
  hkp2000: "P2000", glock: "Glock-18", elite: "Dual Berettas", fiveseven: "Five-SeveN", tec9: "Tec-9", cz75a: "CZ75-Auto",
  revolver: "R8", p250: "P250", mp9: "MP9", mac10: "MAC-10", mp7: "MP7", mp5sd: "MP5-SD", ump45: "UMP-45", p90: "P90",
  bizon: "PP-Bizon", famas: "FAMAS", galilar: "Galil AR", sg556: "SG 553", aug: "AUG", ssg08: "SSG 08", scar20: "SCAR-20",
  g3sg1: "G3SG1", nova: "Nova", xm1014: "XM1014", mag7: "MAG-7", sawedoff: "Sawed-Off", m249: "M249", negev: "Negev",
  hegrenade: "HE", inferno: "Molotov", molotov: "Molotov", incgrenade: "Incendiaria", taser: "Zeus" }[w] || (String(w).startsWith("knife") ? "Cuchillo" : w));

// Si la app se abre directamente en Análisis, analysis.js ya pidió los datos antes de cargar este archivo
if (location.hash === "#analisis") loadBuscador();
