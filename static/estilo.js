"use strict";
// =====================================================================
// Estilo de juego (Análisis): tus 14 rasgos en percentil frente a los profesionales de demos\pro (50 = el pro
// medio), tu estilo (Entry, AWPer, Lurker…) y a qué profesional te pareces. Una fila por rasgo: barra desde el
// 50 hasta tu percentil y una marca con el del pro elegido. Usa app.js ($, api, esc, qs) y analysis.js (dec).
// =====================================================================
let styleData = null, stylePro = 0;
const ST_FMT = { entry: v => dec(v, 0) + " %", open_win: v => dec(v, 0) + " %", awp: v => dec(v, 0) + " %", trade: v => dec(v, 0) + " %",
  flash: v => dec(v, 2), blind: v => dec(v, 2), util: v => dec(v, 1), iso: v => dec(v, 0) + " u", clutch: v => dec(v, 1) + " %",
  kpr: v => dec(v, 2), surv: v => dec(v, 0) + " %", hs: v => dec(v, 0) + " %", first: v => dec(v, 0) + " %", react: v => dec(v, 0) + " ms" };
const stFmt = (k, v) => v == null ? "—" : (ST_FMT[k] || (x => dec(x, 1)))(v);

async function loadStyle() {
  const box = $("#anStyle"); if (!box) return;
  try { styleData = await api("/api/analysis/estilo?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudo medir tu estilo.</div>`; return; }
  renderStyle();
  if (styleData.status?.running) setTimeout(loadStyle, 4000);   // aún se están analizando demos pro
}

function renderStyle() {
  const box = $("#anStyle"), d = styleData;
  if (!d.rounds) { box.innerHTML = `<div class="empty">Necesitas partidas con demo para medir tu estilo.</div>`; return; }
  const hasPro = d.pros >= 10;
  $("#anStyleTag").textContent = hasPro ? `${d.rounds} rondas tuyas · ${d.pros} profesionales` : `${d.rounds} rondas tuyas · frente a tus partidas`;
  const pro = hasPro ? d.similar[stylePro] || d.similar[0] : null;
  const st = d.status || {};
  const rows = d.attrs.filter(a => a.value != null).map(a => {
    const vsLobby = !hasPro || a.pct == null, p = vsLobby ? a.lobby_pct : a.pct;   // «Ciega rivales»: las demos de HLTV no lo traen
    const pv = pro ? pro.attrs[a.key] : null, pp = pro ? pro.pct[a.key] : null;
    const left = p == null ? 50 : Math.min(p, 50), width = p == null ? 0 : Math.abs(p - 50);
    const T_ = s => window.I18N ? I18N.t(s) : s;   // el título va por líneas: cada una se traduce sola
    const tip = [`${T_(a.label)}: ${T_(a.desc)}.`, T_(`Tú: ${stFmt(a.key, a.value)}`) + (p != null ? T_(` · percentil ${p}${vsLobby ? " entre los jugadores de tus partidas" : " entre los pros"}`) : ""),
      a.pro != null ? T_(`Media de los pros: ${stFmt(a.key, a.pro)}`) : "", a.lobby != null ? T_(`Media de tus partidas: ${stFmt(a.key, a.lobby)}`) : ""].filter(Boolean).join("\n")
      + (pv != null ? `\n${pro.name}: ${stFmt(a.key, pv)}` : "") + (a.key === "react" ? "\n(menos es mejor: la barra ya va al revés)" : "");
    return `<div class="st-row" title="${esc(tip)}">
      <span class="st-l">${esc(a.label)}${hasPro && vsLobby ? ` <small class="muted" title="Frente a los jugadores de tus partidas">*</small>` : ""}</span>
      <span class="st-track"><i class="st-mid"></i>${p != null ? `<b class="st-bar ${p >= 50 ? "hi" : "lo"}" style="left:${left}%;width:${width}%"></b><b class="st-dot" style="left:${p}%"></b>` : ""}${pp != null ? `<b class="st-pro" style="left:${pp}%"></b>` : ""}</span>
      <span class="st-v">${stFmt(a.key, a.value)}</span>
      <span class="st-p muted">${pv != null ? stFmt(a.key, pv) : a.pro != null ? stFmt(a.key, a.pro) : a.lobby != null ? stFmt(a.key, a.lobby) : "—"}</span>
    </div>`;
  }).join("");
  const colHead = pro ? esc(pro.name) : hasPro ? "Media pro" : "Tus partidas";
  box.innerHTML = `
    <div class="st-top">
      <div class="st-roles">${d.roles.map(r => `<div class="st-role"><span class="role-chip">${esc(r.role)}</span><small>${esc(r.desc)}</small></div>`).join("")}</div>
      ${pro ? `<div class="st-like"><span class="muted">Te pareces a</span> <b translate="no">${esc(pro.name)}</b>${pro.team ? ` <span class="muted" translate="no">(${esc(pro.team)})</span>` : ""}
        <span class="st-score">${dec(pro.score, 0)} %</span></div>` : ""}
    </div>
    <div class="st-grid">
      <div class="st-rows">
        <div class="st-row st-head"><span></span><span class="st-axis"><small>0</small><small>50 = ${hasPro ? "pro medio" : "jugador medio de tus partidas"}</small><small>100</small></span><span>Tú</span><span>${colHead}</span></div>
        <div class="st-legend"><span><i class="st-k-me"></i>Tú</span>${pro ? `<span><i class="st-k-pro"></i><span translate="no">${esc(pro.name)}</span></span>` : ""}</div>
        ${rows}
      </div>
      ${hasPro ? `<div class="st-side">
        <div class="st-h">Profesionales más parecidos</div>
        ${d.similar.map((s, i) => `<button class="st-sim${i === stylePro ? " on" : ""}" data-i="${i}">
          <span class="st-sim-n"><b translate="no">${esc(s.name)}</b><small class="muted" translate="no">${esc(s.team || "")}</small></span>
          <span class="st-meter"><i style="width:${s.score}%"></i></span><span class="st-sim-v">${dec(s.score, 0)} %</span></button>`).join("")}
        ${pro ? `<div class="st-h" style="margin-top:12px">Lo que más os separa</div>
          <ul class="st-diff">${pro.diff.map(x => `<li><b>${esc(x.label)}</b><span translate="no">: ${I18N.lang === "en" ? "you" : "tú"} ${stFmt(x.key, x.me)}, ${esc(pro.name)} ${stFmt(x.key, x.pro)}</span></li>`).join("")}</ul>
          <small class="muted">${pro.rounds} rondas suyas en ${pro.maps.map(m => MAPS(m)).join(", ")}</small>` : ""}
      </div>` : `<div class="st-side"><div class="st-h">Compárate con los profesionales</div>
        <p class="aim-note">Deja demos de HLTV (botón «GOTV Demo», el .rar tal cual) en la carpeta demos\\pro: la app saca de ellas los lineups y el estilo de sus 10 jugadores. Hacen falta al menos 10 profesionales con 2 mapas.${d.pro_demos ? ` Ahora hay ${d.pro_demos} demos y ${d.pros} profesionales con datos suficientes.` : ""}</p>
        <button class="btn sm" id="stOpenPro">Abrir la carpeta demos\\pro</button></div>`}
    </div>
    ${st.running ? `<p class="aim-note">Analizando demos de profesionales: ${st.done} de ${st.total}…</p>` : ""}
    <p class="aim-note">Cada barra sale del 50 (${hasPro ? "el profesional medio" : "el jugador medio de tus partidas"}) hasta tu percentil: a la derecha, más que la media; a la izquierda, menos. Lo de estilo (primer duelo, AWP, granadas, jugar solo) no es mejor ni peor, describe cómo juegas. El parecido compara los 14 rasgos en desviaciones típicas de los pros, con más peso en los de estilo que en los de puntería. Las demos de HLTV no traen a quién ciega cada flash: «Ciega rivales» se compara con tus partidas. <button class="linkbtn" id="stRoles">Tu rol en cada mapa →</button></p>`;
  box.querySelectorAll(".st-sim").forEach(b => b.onclick = () => { stylePro = +b.dataset.i; renderStyle(); });
  const op = $("#stOpenPro"); if (op) op.onclick = () => fetch("/api/lineups/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ what: "folder" }) });
  $("#stRoles").onclick = () => goSection("an-roles");
}

// Si la app se abre directamente en Análisis, analysis.js ya pidió los datos antes de cargar este archivo
if (location.hash === "#analisis") loadStyle();
