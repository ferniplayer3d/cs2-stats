"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// Cifras con el separador elegido en Apariencia → Números (1.234,5 o 1,234.5)
const THS = () => window.NUMLOC === "en-US" ? "," : ".", DSEP = () => window.NUMLOC === "en-US" ? "." : ",";
const fmt = (v, d = 0) => v == null || Number.isNaN(v) ? "—" : Number(v).toLocaleString(window.NUMLOC || "es-ES", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: Math.abs(v) >= 10000 ? "always" : false });
const MAPS = m => (m || "?").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());
const MODES = { premier: "Premier", competitive: "Competitivo", wingman: "Wingman", casual: "Casual", deathmatch: "Deathmatch", unknown: "Otro", gungameprogressive: "Carrera de armas", faceit: "FACEIT", unranked: "Sin rango" };
const SKILL = ["", "Plata I", "Plata II", "Plata III", "Plata IV", "Plata Élite", "Plata Élite Maestro", "Nova de Oro I", "Nova de Oro II", "Nova de Oro III", "Nova de Oro Maestro", "Guardián Maestro I", "Guardián Maestro II", "Guardián Maestro Élite", "Guardián Maestro Distinguido", "Águila Legendaria", "Águila Legendaria Maestra", "Maestro Supremo de Primera Clase", "Élite Global"];
const SOURCES = { gsi: "en vivo", demo: "demo", "gsi+demo": "vivo+demo", csstats: "csstats", "csstats+demo": "csstats+demo" };
function rankCell(m) {
  if (m.premier_new) {
    const pd = m.premier_old ? m.premier_new - m.premier_old : null;
    return m.premier_new + (pd != null ? ` <span class="${pd >= 0 ? "up" : "down"}">${pd >= 0 ? "+" : ""}${pd}</span>` : "");
  }
  if (m.rank_value && m.mode === "competitive") return `<span title="Rango competitivo de mapa">${esc(SKILL[m.rank_value] || "Rango " + m.rank_value)}</span>`;
  if (m.rank_value && m.mode === "faceit") return `FACEIT nv. ${m.rank_value}`;
  return "—";
}
const date = s => s ? new Date(s).toLocaleString("es-ES", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
const api = (u, o) => fetch(u, o).then(r => r.json());

let metric = "rating";
let summaryData = null;

function toast(msg, ms = 3500) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms);
}
// Configuración → Clips: aviso de jugadas al acabar, textos en los clips 3D y música de fondo (cs2stats/clipextras.py)
async function renderClipsOptsPage(d) {
  const el = $("#clipsOptsPage"); if (!el) return;
  try { d = d || await api("/api/clips/opciones"); } catch { el.innerHTML = `<div class="item err">No se pudieron leer las opciones de los clips.</div>`; return; }
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());
  const song = d.musica ? d.musica.split(/[\\/]/).pop() : "";
  el.innerHTML = `
    <div class="item"><b>Aviso al terminar la partida</b>
      <label class="switch"><input type="checkbox" id="coAviso" ${d.aviso ? "checked" : ""}> Avisarme de mis mejores jugadas (3 bajas o más, clutch…) y ofrecer grabarlas</label>
      <p class="aim-note">Cuando se importa la demo de una partida que acabas de jugar, sale una notificación de Windows y un aviso en la app con botones para crear el clip 2D o 3D de cada jugada.</p></div>
    <div class="item"><b>Textos en los clips 3D</b>
      <label class="switch"><input type="checkbox" id="coTextos" ${d.textos ? "checked" : ""}> Poner encima del vídeo el título de la jugada (p. ej. «4K») y una línea con tu nombre, el mapa y la ronda</label>
      <p class="aim-note">Los pone OBS mientras graba, con dos fuentes de texto de la escena «CS2 STATS» (tus escenas no se tocan). Los clips 2D ya llevan su propio rótulo.</p></div>
    <div class="item"><b>Rayos X en los clips 3D</b>
      <label class="switch"><input type="checkbox" id="coRayosX" ${d.rayos_x ? "checked" : ""}> Mostrar a los jugadores a través de las paredes (rayos X de CS2)</label>
      <p class="aim-note">Al ver una demo, CS2 dibuja la silueta de todos los jugadores a través de las paredes. Desactivado, el clip se ve como lo viste tú en la partida. Al acabar de grabar, CS2 vuelve a quedar como lo tenías.</p></div>
    <div class="item"><b>Música de fondo</b>
      <label class="switch"><input type="checkbox" id="coMusOn" ${d.musica_on ? "checked" : ""}${d.musica ? "" : " disabled"}> Añadir música a los clips 2D y 3D</label>
      <div class="co-mus"><button class="btn sm" id="coMusPick">${d.musica ? "Cambiar canción" : "Elegir canción…"}</button>
        <span class="muted">${song ? esc(song) : "ninguna elegida"}</span>
        ${d.musica ? `<button class="linkbtn" id="coMusDel">Quitar</button>` : ""}</div>
      <label class="co-vol">Volumen de la música <input type="range" id="coVol" min="5" max="100" step="5" value="${d.volumen}"><b id="coVolV">${d.volumen} %</b></label>
      <p class="aim-note">Un archivo de audio tuyo (MP3, M4A, WAV, OGG…). Se mezcla por debajo del sonido del juego, se repite si es corta y se apaga en los 2 últimos segundos. El vídeo no se vuelve a comprimir. ${d.ffmpeg ? "" : "<b>Necesita ffmpeg</b>, que no está en este PC."} Usa música que puedas publicar: las redes sociales silencian o bloquean los vídeos con canciones con derechos.</p></div>`;
  const save = async b => renderClipsOptsPage(await post("/api/clips/opciones", b));
  $("#coAviso").onchange = e => save({ aviso: e.target.checked });
  $("#coTextos").onchange = e => save({ textos: e.target.checked });
  $("#coRayosX").onchange = e => save({ rayos_x: e.target.checked });
  $("#coMusOn").onchange = e => save({ musica_on: e.target.checked });
  $("#coVol").oninput = e => { $("#coVolV").textContent = e.target.value + " %"; };
  $("#coVol").onchange = e => save({ volumen: +e.target.value });
  $("#coMusPick").onclick = async () => { toast("Elige la canción en la ventana de Windows…"); const r = await post("/api/clips/musica/elegir"); renderClipsOptsPage(r); if (!r.cancelled) toast("Música elegida: " + r.musica.split(/[\\/]/).pop()); };
  const del = $("#coMusDel"); if (del) del.onclick = () => save({ quitar_musica: true });
}

// Aviso al acabar la partida: tus mejores jugadas, con botones para grabarlas
let avisoShown = null;
function showJugadasAviso(av) {
  if (!av || avisoShown === av.at) return;
  avisoShown = av.at;
  let el = $("#jugAviso");
  if (!el) { el = document.createElement("div"); el.id = "jugAviso"; el.className = "jug-aviso"; document.body.appendChild(el); }
  const big = h => h.kinds.includes("ace") ? "ACE" : h.kinds.includes("4k") ? "4K" : h.kinds.includes("clutch") ? (h.tags.find(t => t.startsWith("1v")) || "Clutch").split(" ")[0] : "3K";
  el.innerHTML = `<div class="ja-h"><b>¡Jugadas para clip!</b> <span class="muted">${esc(MAPS(av.map))}</span><button class="close" id="jaX" title="Cerrar" aria-label="Cerrar">✕</button></div>
    ${av.items.map((h, i) => `<div class="ja-it"><span class="ja-big">${esc(big(h))}</span><span class="ja-t">Ronda ${h.round}<small>${esc(h.tags.join(" · "))}</small></span>
      <button class="btn sm" data-a="2d" data-i="${i}" title="Crear el clip 2D">🎬 2D</button><button class="btn sm" data-a="3d" data-i="${i}" title="Grabarlo con CS2 y OBS">🎥 3D</button>
      <button class="btn sm ghost" data-a="rp" data-i="${i}" title="Verla en la Replay">▶</button></div>`).join("")}`;
  el.hidden = false;
  const close = () => { el.hidden = true; fetch("/api/clips/aviso/visto", { method: "POST" }); };
  $("#jaX").onclick = close;
  el.querySelectorAll("[data-a]").forEach(b => b.onclick = () => {
    const h = av.items[+b.dataset.i], a = b.dataset.a;
    close();
    if (a === "rp") { window.Replay && Replay.open(h.match_id, h.round, { tick: h.tick, follow: true, play: true }); return; }
    goSection(a === "2d" ? "clips-2d" : "clips-3d");
    setTimeout(() => { if (a === "2d") startClipJob([h]); else startClip3D([h]); }, 600);
  });
}

// Configuración → Archivos guardados: una carpeta para cada cosa que crea la app y el «Guardar como»
async function renderSavesPage(d) {
  const el = $("#savesPage"); if (!el) return;
  try { d = d || await api("/api/saves"); } catch { el.innerHTML = `<div class="item err">No se pudo leer dónde se guardan los archivos.</div>`; return; }
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());
  el.innerHTML = `
    <div class="item"><b>Al guardar</b>
      <label class="switch"><input type="checkbox" id="saveAsk" ${d.ask ? "checked" : ""}> Preguntar dónde guardar cada archivo (ventana «Guardar como» de Windows)</label>
      <p class="aim-note">La primera vez que guardas cada tipo de archivo eliges su carpeta; después va directo ahí. Con esta opción, además, sale cada vez con la carpeta de abajo y un nombre ya puesto: puedes cambiar los dos o pulsar Guardar sin más. Desactivado, cada cosa va directa a su carpeta. En los clips se pregunta antes de crearlos (si cancelas, no se crean).</p></div>
    ${d.kinds.map(k => `<div class="item save-dir"><b>${esc(k.label)}</b>
      ${k.custom ? `<code title="${esc(k.dir)}">${esc(k.dir)}</code>` : `<code class="muted">Sin elegir</code>`}
      <div class="save-btns"><button class="btn sm" data-pick="${k.id}">${k.custom ? "Cambiar…" : "Elegir…"}</button>
        ${k.custom ? `<button class="btn ghost sm" data-open="${k.id}">Abrir</button><button class="btn ghost sm" data-reset="${k.id}">Quitar</button>`
          : `<small class="muted">${k.id === "backups" ? "sin carpeta no se hacen copias automáticas" : "se pregunta la primera vez que guardes"}</small>`}</div></div>`).join("")}`;
  $("#saveAsk").onchange = async e => { renderSavesPage(await post("/api/saves/ask", { on: e.target.checked })); toast(e.target.checked ? "Se preguntará dónde guardar cada archivo" : "Cada cosa irá directa a su carpeta"); };
  el.querySelectorAll("[data-pick]").forEach(b => b.onclick = async () => {
    b.disabled = true; b.textContent = "Elige la carpeta en Windows…";
    try { const r = await post("/api/saves/folder/choose", { kind: b.dataset.pick }); if (r.ok) toast("Se guardará en " + r.dir, 4000); renderSavesPage(r.info); }
    catch { toast("No se pudo abrir el selector de carpetas"); renderSavesPage(); }
  });
  el.querySelectorAll("[data-open]").forEach(b => b.onclick = () => post("/api/saves/folder/open", { kind: b.dataset.open }));
  el.querySelectorAll("[data-reset]").forEach(b => b.onclick = async () => { const r = await post("/api/saves/folder/reset", { kind: b.dataset.reset }); toast("Carpeta quitada: se preguntará la próxima vez que se guarde", 4000); renderSavesPage(r.info); });
}

// Configuración → Exportar datos: Excel, CSV o JSON de tus partidas, marcadores, rondas, armas, jugadas e inventario
const EXP = { fmt: "xlsx", sets: null, filtered: false };
async function renderExportPage() {
  const el = $("#exportPage"); if (!el) return;
  let d;
  try { d = await api("/api/exportar?" + qs()); } catch { el.innerHTML = `<div class="item err">No se pudo preparar la exportación.</div>`; return; }
  if (!EXP.sets) EXP.sets = [...d.sets];
  const c = EXP.filtered ? d.filtered : d.all, n = v => v == null ? "" : ` <small class="muted">${v.toLocaleString(window.NUMLOC || "es-ES")} filas</small>`;
  const anyFilter = $("#fMode")?.value || $("#fMap")?.value || $("#fLast")?.value;
  el.innerHTML = `
    <div class="item"><b>Qué exportar</b>
      <div class="exp-sets">${d.sets.map(s => `<label class="switch"><input type="checkbox" data-s="${s}" ${EXP.sets.includes(s) ? "checked" : ""}> ${esc(d.labels[s])}${n(c[s])}</label>`).join("")}</div>
      <label class="switch" style="margin-top:8px"><input type="checkbox" id="expFil" ${EXP.filtered ? "checked" : ""} ${anyFilter ? "" : "disabled"}> Solo lo que dejan ver los filtros de arriba (modo, mapa y últimas partidas)${anyFilter ? "" : ` <small class="muted">(ahora no hay ninguno puesto)</small>`}</label>
    </div>
    <div class="item"><b>Formato</b>
      <div class="seg" id="expFmt">${[["xlsx", "Excel"], ["csv", "CSV"], ["json", "JSON"]].map(([k, l]) => `<button data-k="${k}"${k === EXP.fmt ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
      <p class="aim-note">${{ xlsx: "Un libro de Excel con una hoja para cada cosa, con filtros y la cabecera fija. Se abre bien en Excel, LibreOffice y Google Sheets.",
        csv: "Un .zip con un archivo .csv por cada cosa (UTF-8, separado por comas): para otras herramientas o tus propios análisis.",
        json: "Un solo archivo con todo y los nombres de columna de la base de datos: para programar." }[EXP.fmt]}</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center"><button class="btn" id="expGo" ${EXP.sets.length ? "" : "disabled"}>Exportar</button>
        <small class="muted">Se guarda en ${d.custom ? `<code>${esc(d.dir)}</code>` : "la carpeta que elijas la primera vez"} (Archivos guardados).</small></div>
      <div id="expOut"></div>
    </div>`;
  el.querySelectorAll("[data-s]").forEach(i => i.onchange = () => { EXP.sets = [...el.querySelectorAll("[data-s]:checked")].map(x => x.dataset.s); renderExportPage(); });
  $("#expFil").onchange = e => { EXP.filtered = e.target.checked; renderExportPage(); };
  $("#expFmt").onclick = e => { const b = e.target.closest("button"); if (b) { EXP.fmt = b.dataset.k; renderExportPage(); } };
  $("#expGo").onclick = async () => {
    const b = $("#expGo"); b.disabled = true; b.textContent = "Exportando…";
    try {
      const r = await fetch("/api/exportar?" + qs(), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fmt: EXP.fmt, sets: EXP.sets, filtered: EXP.filtered && !!anyFilter }) }).then(r => r.json());
      if (r.cancelled) { toast("No se ha exportado nada"); return; }
      if (!r.ok) throw new Error(r.message);
      $("#expOut").innerHTML = `<div class="exp-ok">✓ <b>${esc(r.name)}</b> <small class="muted">${(r.size / 1024).toFixed(0)} KB</small> <button class="linkbtn" id="expShow">Ver en la carpeta</button></div>`;
      $("#expShow").onclick = () => revealSaved(r.path);
      toast("Datos exportados: " + r.name, 4000);
    } catch (e) { toast("No se pudo exportar: " + (e.message || e), 5000); }
    finally { b.disabled = false; b.textContent = "Exportar"; }
  };
}

// «Guardar como» de Windows antes de guardar algo (si está activado en Configuración → Archivos guardados).
// Devuelve {ask:false} (no hay que preguntar), {cancelled:true} o {path}. El cuadro lo abre el servidor (es el
// de Windows) y puede tardar un segundo en salir; mientras, se avisa aquí.
async function askSaveAs(kind, name) {
  toast("Elige dónde guardarlo en la ventana de Windows…", 60000);
  try {
    const r = await fetch("/api/saves/save-as", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, name }) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.message || r.status);
    return d;
  } finally { $("#toast").hidden = true; }
}
const savedUrl = p => "/api/saves/file?path=" + encodeURIComponent(p);
const revealSaved = p => fetch("/api/saves/reveal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: p }) });
function qs() {
  const p = new URLSearchParams();
  if ($("#fMode").value) p.set("mode", $("#fMode").value);
  if ($("#fMap").value) p.set("map", $("#fMap").value);
  if ($("#fLast").value) p.set("last", $("#fLast").value);
  return p.toString();
}

// ---------- Resumen ----------
async function loadSummary() {
  const d = summaryData = await api("/api/summary?" + qs());
  fillSelect($("#fMode"), d.filters.modes, m => MODES[m] || m);
  fillSelect($("#fMap"), d.filters.maps, MAPS);
  renderPremier(d.premier);
  renderKpis(d.kpis);
  renderChart();
  renderMaps(d.maps);
  renderWeapons(d.weapons);
}
function fillSelect(sel, values, label) {
  const cur = sel.value;
  const first = sel.options[0].outerHTML;
  sel.innerHTML = first + values.map(v => `<option value="${esc(v)}">${esc(label(v))}</option>`).join("");
  sel.value = values.includes(cur) ? cur : "";
}
function renderPremier(p) {
  const el = $("#premier");
  if (!p) { el.hidden = true; return; }
  const diff = p.premier_old ? p.premier_new - p.premier_old : null;
  const tier = premierTier(p.premier_new);
  el.hidden = false;
  // El color sale del rating cada vez que se pinta: si bajas o subes de franja, cambia solo
  el.className = `premier tier-${tier.n}`;
  el.style.setProperty("--tier", tier.color);
  el.title = `Premier ${tier.range} · ${tier.name}${diff != null ? ` · última partida ${diff >= 0 ? "+" : ""}${diff}` : ""}`;
  el.innerHTML = `<span class="prem-label">Premier</span>` +
    `<span class="prem-badge"><i class="prem-stripes"></i><b>${String(Math.round(p.premier_new)).replace(/\B(?=(\d{3})+(?!\d))/g, THS())}</b></span>` +
    (diff != null ? `<small class="prem-diff ${diff >= 0 ? "up" : "down"}">${diff >= 0 ? "▲ +" : "▼ "}${Math.abs(diff).toLocaleString(window.NUMLOC || "es-ES")}</small>` : "");
}
// Franjas de Premier con los colores del juego (cada 5.000 puntos)
const PREMIER_TIERS = [
  { min: 0, color: "#b0c3d9", name: "Gris" },
  { min: 5000, color: "#8cc6ff", name: "Azul claro" },
  { min: 10000, color: "#6a7dff", name: "Azul" },
  { min: 15000, color: "#c166ff", name: "Morado" },
  { min: 20000, color: "#f03cff", name: "Rosa" },
  { min: 25000, color: "#eb4b4b", name: "Rojo" },
  { min: 30000, color: "#fed700", name: "Oro" },
];
function premierTier(v) {
  let i = 0;
  PREMIER_TIERS.forEach((t, j) => { if (v >= t.min) i = j; });
  const t = PREMIER_TIERS[i], next = PREMIER_TIERS[i + 1];
  const fmtN = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, THS());
  return { n: i, color: t.color, name: t.name, range: next ? `${fmtN(t.min)}–${fmtN(next.min - 1)}` : `${fmtN(t.min)}+` };
}
function renderKpis(k) {
  const tiles = [
    ["Partidas", k.matches, `${k.wins}${RL.W} · ${k.losses}${RL.L}${k.ties ? ` · ${k.ties}${RL.T}` : ""}`],
    ["% Victorias", k.winrate != null ? fmt(k.winrate, 1) + "%" : "—", ""],
    ["Rating", fmt(k.rating, 2), "3.0, como HLTV"],
    ["K/D", fmt(k.kd, 2), `${thou(k.kills ?? 0)} / ${thou(k.deaths ?? 0)}`],
    ["ADR", fmt(k.adr, 1), "daño medio por ronda"],
    ["HS %", k.hs != null ? fmt(k.hs, 1) + "%" : "—", ""],
    ["KAST", k.kast != null ? fmt(k.kast, 1) + "%" : "—", `solo tus ${k.detail_n} partidas con demo`],
    ["Duelos iniciales", k.opening != null ? fmt(k.opening, 1) + "%" : "—", `ganados · ${k.detail_n} con demo`],
    ["Multikills", (k.k3 ?? 0) + (k.k4 ?? 0) + (k.k5 ?? 0), `3K ${k.k3 ?? 0} · 4K ${k.k4 ?? 0} · ACE ${k.k5 ?? 0}`],
  ];
  $("#kpis").innerHTML = tiles.map(([l, v, s]) =>
    `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  loadMoney();
}

// Dinero del juego: $ con punto en los miles desde 1.000
const cash = v => (v < 0 ? "-" : "") + "$" + String(Math.abs(Math.round(v || 0))).replace(/\B(?=(\d{3})+(?!\d))/g, THS());
// Acumulado de todas tus partidas en vivo (no depende de los filtros); se actualiza durante la partida
async function loadMoney() {
  try { renderMoney(await api("/api/money")); } catch { }
}
function renderMoney(m) {
  const box = $("#moneyBox"); if (!box) return;
  m = m || { earned: 0, spent: 0, total: 0, matches: 0 };
  const per = n => m.matches ? `${cash(n / m.matches)} por partida` : "";
  box.innerHTML = `
    <div class="money-head">Dinero en partida · ${m.reset_at ? `desde el ${new Date(m.reset_at).toLocaleDateString("es-ES", { day: "numeric", month: "short" })}` : "acumulado"}${m.live ? ' <span class="res live">EN VIVO</span>' : ""}</div>
    <div class="money-row earned"><span class="ml">GANADO</span><span class="mv">${cash(m.earned)}</span><span class="ms">${per(m.earned)}</span></div>
    <div class="money-row spent"><span class="ml">GASTADO</span><span class="mv">${cash(m.spent)}</span><span class="ms">${per(m.spent)}</span></div>
    <div class="money-row total"><span class="ml">TOTAL</span><span class="mv">${cash(m.total)}</span><span class="ms">${m.matches ? `${m.matches} ${m.matches === 1 ? "partida" : "partidas"} en vivo` : "Juega con la app abierta para registrarlo"}</span></div>`;
}

// ---------- Gráfico de línea (SVG propio) ----------
const METRICS = {
  rating: { t: "Rating por partida", d: 2, ref: 1 },
  adr: { t: "ADR por partida", d: 1 },
  kd: { t: "K/D por partida", d: 2, ref: 1 },
  premier_new: { t: "Evolución Premier", d: 0 },
};
// Zoom del gráfico: ventana visible en índices de partida [a, b] (null = todo)
let chartView = null, chartKey = "";
// En Premier, miles con punto: 1.000, 17.946
const cfmt = (v, d) => metric === "premier_new" && v != null && !Number.isNaN(v)
  ? (v < 0 ? "-" : "") + String(Math.round(Math.abs(v))).replace(/\B(?=(\d{3})+(?!\d))/g, THS())
  : fmt(v, d);
const MIN_SPAN = 4;  // como mucho, 5 partidas en pantalla
function setChartView(a, b, n) {
  const span = Math.max(MIN_SPAN, Math.min(n - 1, b - a));
  if (span >= n - 1) { chartView = null; return; }
  a = Math.max(0, Math.min(n - 1 - span, a));
  chartView = { a, b: a + span };
}
function renderChart() {
  const el = $("#chart");
  $("#chartTitle").textContent = METRICS[metric].t;
  const pts = (summaryData?.trend || []).map(m => ({ ...m, kd: m.deaths ? m.kills / m.deaths : null }))
    .filter(m => m[metric] != null);
  if (pts.length < 2) { $("#chartLegend").innerHTML = ""; el.innerHTML = `<div class="empty">Necesitas al menos 2 partidas con este dato.</div>`; return; }
  const key = `${metric}|${pts.length}|${pts[0].id}|${pts[pts.length - 1].id}`;
  const fresh = key !== chartKey;   // dato o filtro nuevo: la línea se dibuja
  if (fresh) { chartKey = key; chartView = null; }  // otro dato o filtro: vuelve a verlo todo
  const A = chartView ? chartView.a : 0, B = chartView ? chartView.b : pts.length - 1;
  const i0 = Math.max(0, Math.floor(A)), i1 = Math.min(pts.length - 1, Math.ceil(B));
  const W = el.clientWidth || 800, H = el.clientHeight || 240, P = { l: 44, r: 12, t: 10, b: 26 };
  const vals = pts.map(p => p[metric]);
  const vis = vals.slice(i0, i1 + 1);
  let lo = Math.min(...vis), hi = Math.max(...vis);
  if (METRICS[metric].ref != null) { lo = Math.min(lo, METRICS[metric].ref); hi = Math.max(hi, METRICS[metric].ref); }
  const pad = (hi - lo) * 0.1 || 1; lo -= pad; hi += pad;
  if (metric !== "premier_new") lo = Math.max(0, lo);
  const PW = W - P.l - P.r;
  const x = i => P.l + ((i - A) * PW) / (B - A);
  const y = v => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const ticks = niceTicks(lo, hi, 4);
  const dDec = metric === "premier_new" ? 0 : METRICS[metric].d === 2 ? 1 : 0;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${METRICS[metric].t}">` +
    `<defs><clipPath id="plotClip"><rect x="${P.l - 5}" y="0" width="${PW + 10}" height="${H}"/></clipPath></defs>`;
  for (const t of ticks) s += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/>` +
    `<text x="${P.l - 8}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${cfmt(t, dDec)}</text>`;
  const ref = METRICS[metric].ref;
  if (ref != null) s += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(ref)}" y2="${y(ref)}" stroke="var(--axis)" stroke-dasharray="4 4"/>`;
  // Separadores de temporada Premier: se dibujan antes que la línea para quedar de fondo
  if (metric === "premier_new" && summaryData?.seasons?.length) {
    let lastLx = -1e9, row = 0;
    summaryData.seasons.forEach(se => {
      const idx = pts.findIndex(p => p.played_at >= se.start);
      if (idx < 0) return;
      let sx = idx === 0 ? x(0) : (x(idx - 1) + x(idx)) / 2;
      if (sx > W - P.r) return;
      // Temporada que empezó antes de la zona visible: su etiqueta se queda pegada al borde izquierdo
      const next = summaryData.seasons.find(o => o.start > se.start);
      const nextIdx = next ? pts.findIndex(p => p.played_at >= next.start) : -1;
      if (sx < P.l) { if (nextIdx >= 0 && (x(nextIdx - 1) + x(nextIdx)) / 2 <= P.l + 30) return; sx = P.l; }
      if (idx > 0 && sx > P.l) s +=`<line x1="${sx}" x2="${sx}" y1="${P.t}" y2="${H - P.b}" stroke="var(--neon)" stroke-opacity=".45" stroke-width="1" stroke-dasharray="5 5"/>`;
      // Si la etiqueta choca con la anterior, bájala una fila
      row = sx - lastLx < 26 ? (row + 1) % 3 : 0;
      lastLx = sx;
      s += `<text x="${sx + 4}" y="${P.t + 12 + row * 13}" font-size="11" font-weight="600" fill="var(--neon)" fill-opacity=".85">T${se.season}</text>`;
    });
    pts.forEach(p => { p._season = [...summaryData.seasons].reverse().find(se => p.played_at >= se.start)?.season; });
  }
  const vStart = Math.ceil(A - 1e-9), vEnd = Math.floor(B + 1e-9), nVis = vEnd - vStart + 1;
  const step = Math.max(1, Math.ceil(nVis / 8));
  const multiYear = new Date(pts[vStart].played_at).getFullYear() !== new Date(pts[vEnd].played_at).getFullYear();
  const dfmt = multiYear ? { month: "short", year: "2-digit" } : { day: "2-digit", month: "short" };
  for (let i = vStart; i <= vEnd; i++) {
    if ((i - vStart) % step && i !== vEnd) continue;
    if (i !== vEnd && vEnd - i < step / 2 && i !== vStart) continue;  // que no se pisen con la última
    s += `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === vStart && x(i) < P.l + 30 ? "start" : i === vEnd && x(i) > W - P.r - 30 ? "end" : "middle"}" font-size="11" fill="var(--muted)">${new Date(pts[i].played_at).toLocaleDateString("es-ES", dfmt)}</text>`;
  }
  const line = (ys, attrs) => `<path d="${ys.map((v, i) => i < i0 - 1 || i > i1 + 1 ? "" : `${i === Math.max(0, i0 - 1) ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")}" fill="none" stroke-linejoin="round" ${attrs}/>`;
  const big = pts.length > 30, many = nVis > 30;
  let avg = null;
  if (big) {
    // Media de las últimas 10 partidas; en Premier no cruza de una temporada a otra (el rating se reinicia)
    const N = 10;
    avg = vals.map((_, i) => {
      let w = pts.slice(Math.max(0, i - N + 1), i + 1);
      if (metric === "premier_new") w = w.filter(p => p._season === pts[i]._season);
      return w.reduce((a, p) => a + p[metric], 0) / w.length;
    });
    pts.forEach((p, i) => p._avg = avg[i]);
  }
  s += `<g clip-path="url(#plotClip)">`;
  if (many) {
    // Con muchas partidas en pantalla: cada partida en gris fino y la media como línea principal
    s += line(vals, `stroke="var(--muted)" stroke-opacity=".45" stroke-width="1"`);
    s += line(avg, `class="neon-line" stroke="var(--neon)" stroke-width="2"`);
  } else {
    // Con zoom (o pocas partidas): cada partida con su punto de victoria/derrota
    if (avg) s += line(avg, `stroke="var(--neon)" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="4 3"`);
    s += line(vals, `class="neon-line" stroke="var(--neon)" stroke-width="2"`);
    const r = nVis > 18 ? 3 : 4;
    for (let i = vStart; i <= vEnd; i++) { const p = pts[i]; s += `<circle cx="${x(i)}" cy="${y(p[metric])}" r="${r}" fill="${p.result === "W" ? "var(--good)" : p.result === "L" ? "var(--bad)" : "var(--muted)"}" stroke="var(--surface)" stroke-width="2"/>`; }
  }
  s += `</g>`;
  $("#chartLegend").innerHTML = (many
    ? `<span class="lg"><i style="background:var(--neon)"></i>Media de 10 partidas</span><span class="lg"><i style="background:var(--muted)"></i>Cada partida</span>`
    : `<span class="lg"><i style="background:var(--good)"></i>Victoria</span><span class="lg"><i style="background:var(--bad)"></i>Derrota</span>` +
      (avg ? `<span class="lg"><i style="background:var(--neon);opacity:.5"></i>Media de 10</span>` : "")) +
    (chartView ? `<span class="lg zoom-info">Partidas ${vStart + 1}–${vEnd + 1} de ${pts.length}</span>` : "");
  s += `<line id="xh" y1="${P.t}" y2="${H - P.b}" stroke="var(--muted)" visibility="hidden"/>`;
  s += `<rect x="${P.l}" y="0" width="${PW}" height="${H}" fill="transparent" id="hit"/></svg>`;
  s += `<div class="zoom-ctl"><button data-z="in" title="Acercar">+</button><button data-z="out" title="Alejar"${chartView ? "" : " disabled"}>−</button>` +
    `<button data-z="reset" title="Ver todas las partidas"${chartView ? "" : " disabled"}>Todo</button></div>` +
    (chartView ? `<div class="zoom-bar"><i style="left:${(100 * A / (pts.length - 1)).toFixed(2)}%;width:${(100 * (B - A) / (pts.length - 1)).toFixed(2)}%"></i></div>` : "");
  el.innerHTML = s;
  if (window.Anim && !chartView && (fresh || Anim.entering())) Anim.chart(el);
  el.classList.toggle("zoomed", !!chartView);
  const svg = el.querySelector("svg"), tip = $("#tip"), xh = el.querySelector("#xh");
  const hit = el.querySelector("#hit");
  const idxAt = e => {
    const r = svg.getBoundingClientRect();
    return A + (((e.clientX - r.left) * (W / r.width) - P.l) / PW) * (B - A);
  };
  const n = pts.length;
  const zoomAt = (f, c) => {  // f < 1 acerca, f > 1 aleja; c = partida que se queda bajo el ratón
    const span = (B - A) * f;
    setChartView(c - (c - A) * f, c - (c - A) * f + span, n);
    renderChart();
  };
  el.querySelector(".zoom-ctl").onclick = e => {
    const z = e.target.dataset?.z; if (!z) return;
    if (z === "reset") { chartView = null; renderChart(); } else zoomAt(z === "in" ? 0.5 : 2, (A + B) / 2);
  };
  // Rueda del ratón: zoom centrado en el ratón (si ya está todo a la vista, deja hacer scroll a la página)
  el.onwheel = e => {
    if (!svg.contains(e.target)) return;
    const out = e.deltaY > 0;
    if (out && !chartView) return;
    if (!out && B - A <= MIN_SPAN + 1e-6) { e.preventDefault(); return; }
    e.preventDefault();
    tip.hidden = true;
    zoomAt(out ? 1.25 : 0.8, Math.max(0, Math.min(n - 1, idxAt(e))));
  };
  // Arrastrar para moverse por el gráfico con zoom
  let drag = null;
  hit.addEventListener("mousedown", e => {
    if (!chartView || e.button !== 0) return;
    const r = svg.getBoundingClientRect();
    drag = { x: e.clientX, a: A, per: (B - A) / (PW * r.width / W), moved: false };
    e.preventDefault();
    const move = ev => {
      const dx = ev.clientX - drag.x;
      if (Math.abs(dx) > 3) drag.moved = true;
      if (!drag.moved) return;
      tip.hidden = true;
      setChartView(drag.a - dx * drag.per, drag.a - dx * drag.per + (B - A), n);
      cancelAnimationFrame(drag.raf); drag.raf = requestAnimationFrame(renderChart);
    };
    const up = () => {
      removeEventListener("mousemove", move); removeEventListener("mouseup", up);
      chartDragged = drag.moved; drag = null; el.classList.remove("dragging");
    };
    el.classList.add("dragging");
    addEventListener("mousemove", move); addEventListener("mouseup", up);
  });
  hit.addEventListener("dblclick", () => { chartView = null; renderChart(); });
  hit.addEventListener("mousemove", e => {
    if (el.classList.contains("dragging")) return;
    const i = Math.max(vStart, Math.min(vEnd, Math.round(idxAt(e))));
    const p = pts[i];
    xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.innerHTML = `<b>${cfmt(p[metric], METRICS[metric].d)}</b> ${metric === "premier_new" ? "Premier" : METRICS[metric].t.split(" ")[0]}${p._avg != null ? ` · media ${cfmt(p._avg, METRICS[metric].d)}` : ""}${metric === "premier_new" && p._season ? ` · Temporada ${p._season}` : ""}<br>${MAPS(p.map)} · <span class="res ${p.result}">${resLabel(p.result)}</span><br>${p.kills}/${p.deaths} · ${date(p.played_at)}`;
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (e.clientY - tip.offsetHeight - 10) + "px";
  });
  hit.addEventListener("mouseleave", () => { tip.hidden = true; xh.setAttribute("visibility", "hidden"); });
  hit.addEventListener("click", e => {
    if (chartDragged) { chartDragged = false; return; }  // fue un arrastre, no un clic
    openMatch(pts[Math.max(vStart, Math.min(vEnd, Math.round(idxAt(e))))].id);
  });
}
let chartDragged = false;
function niceTicks(lo, hi, n) {
  const span = hi - lo, raw = span / n, mag = 10 ** Math.floor(Math.log10(raw));
  const st = [1, 2, 2.5, 5, 10].map(m => m * mag).find(m => m >= raw) || raw;
  const out = []; for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) out.push(+v.toFixed(6));
  return out;
}
// Rating coloreado (solo el número), con los tramos orientativos del rating 3.0 (1,00 = media):
// < 0,95 por debajo (rojo) · 0,95–1,09 en la media (naranja) · 1,10–1,29 muy bueno (verde) · ≥ 1,30 nivel excepcional (dorado)
const RATING_TIERS = [[0.95, "rt-low", "Por debajo de la media"], [1.10, "rt-mid", "En la media"],
  [1.30, "rt-good", "Muy bueno"], [Infinity, "rt-elite", "Nivel excepcional"]];
const ratingTier = v => RATING_TIERS.find(([hi]) => v < hi);
function ratingNum(v, est) {
  if (v == null || Number.isNaN(v)) return "—";
  const [, cls, name] = ratingTier(v);
  // est: partida sin demo (csstats, FACEIT, en vivo): rating 3.0 estimado con el marcador (error medio ±0,04)
  return est ? `<span class="rt ${cls} est" title="${name} · rating 3.0 estimado con el marcador (no hay demo): suele fallar ±0,05">≈${fmt(v, 2)}</span>`
    : `<span class="rt ${cls}" title="${name}">${fmt(v, 2)}</span>`;
}
const RL = I18N.lang === "es" ? { W: "V", L: "D", T: "E" } : { W: "W", L: "L", T: "D" };   // victoria/derrota/empate
const resLabel = r => (I18N.lang === "es" ? { W: "V", L: "D", T: "E" } : { W: "W", L: "L", T: "D" })[r] || "…";

function renderMaps(maps) {
  if (!maps.length) { $("#maps").innerHTML = `<div class="empty">Sin partidas todavía.</div>`; return; }
  $("#maps").innerHTML = `<div class="table-wrap"><table><thead><tr><th>Mapa</th><th class="n">Partidas</th><th class="n">% Vic.</th><th class="n">K/D</th><th class="n">ADR</th><th class="n">Rating</th></tr></thead><tbody>` +
    maps.map(m => `<tr class="click" data-map="${esc(m.map)}"><td>${esc(MAPS(m.map))}</td><td class="n">${m.n}</td><td class="n">${fmt(m.winrate, 0)}%</td><td class="n">${fmt(m.kd, 2)}</td><td class="n">${fmt(m.adr, 1)}</td><td class="n">${fmt(m.rating, 2)}</td></tr>`).join("") +
    `</tbody></table></div>`;
  $("#maps").querySelectorAll("tr[data-map]").forEach(tr => tr.onclick = () => { $("#fMap").value = tr.dataset.map; refresh(); });
}
// Nombres tal cual salen en CS2 (resource/csgo_spanish.txt)
const WEAPON_NAMES = {
  ak47: "AK-47", aug: "AUG", awp: "AWP", deagle: "Desert Eagle", elite: "Berettas dobles", famas: "FAMAS",
  fiveseven: "Five-seveN", g3sg1: "G3SG1", galilar: "Galil AR", glock: "Glock-18", hkp2000: "P2000", m249: "M249",
  m4a1: "M4A4", m4a1_silencer: "M4A1-S", mac10: "MAC-10", p90: "P90", ump45: "UMP-45", xm1014: "XM1014",
  bizon: "PP-Bizon", mag7: "MAG-7", negev: "Negev", sawedoff: "Recortada", tec9: "Tec-9", taser: "Zeus x27",
  mp7: "MP7", mp5sd: "MP5-SD", mp9: "MP9", nova: "Nova", p250: "P250", cz75a: "CZ75-Auto", scar20: "SCAR-20",
  sg556: "SG 553", ssg08: "SSG 08", revolver: "Revólver R8", usp_silencer: "USP-S",
  hegrenade: "Granada AE", inferno: "Molotov", molotov: "Molotov", incgrenade: "Granada incendiaria",
  flashbang: "Granada aturdidora", smokegrenade: "Granada de humo", decoy: "Granada señuelo", planted_c4: "Explosivo C4",
  bayonet: "Bayoneta", knife_flip: "Cuchillo plegable", knife_gut: "Cuchillo Destripador", knife_css: "Cuchillo clásico",
  knife_m9_bayonet: "Bayoneta M9", knife_karambit: "Karambit", knife_tactical: "Cuchillo del Cazador",
  knife_butterfly: "Cuchillo Mariposa", knife_falchion: "Cuchillo Alfanje", knife_push: "Dagas Sombrías",
  knife_survival_bowie: "Cuchillo Bowie", knife_cord: "Cuchillo encordado", knife_canis: "Cuchillo de supervivencia",
  knife_ursus: "Cuchillo ursus", knife_gypsy_jackknife: "Navaja", knife_outdoor: "Cuchillo nómada",
  knife_widowmaker: "Cuchillo Garra", knife_stiletto: "Estilete", knife_skeleton: "Cuchillo esqueletizado",
  knife_kukri: "Cuchillo kukri", knifegg: "Cuchillo dorado",
};
const weaponName = w => (WEAPON_NAMES[w] || (/knife|bayonet/.test(w) ? "Cuchillo" : w.replace(/_/g, " "))).toUpperCase();
// Icono del arma en línea con el texto (mapas de calor); el nombre del juego queda como texto alternativo
const wIcon = w => {
  w = String(w || "").replace(/^weapon_/, "");
  if (!w || w === "?") return "";
  const n = esc(weaponName(w));
  return `<span class="wi" role="img" aria-label="${n}" title="${n}" style="--icon:url('/api/weapon-icon/${encodeURIComponent(w)}')"></span>`;
};
const weaponIcon = w =>`<span class="wicon" style="--icon:url('/api/weapon-icon/${encodeURIComponent(w)}')"></span>`;

function renderWeapons(ws) {
  if (!ws.length) { $("#weapons").innerHTML = `<div class="empty">Importa demos para ver tus armas.</div>`; return; }
  const max = Math.max(...ws.map(w => w.kills));
  $("#weapons").innerHTML = `<div class="wbars"><div class="whead"><span></span><span></span><span>Bajas</span><span>HS</span><span>Precisión</span></div>` +
    ws.map(w =>
      `<div class="row" title="${w.kills} bajas · ${w.hs} headshots (${fmt(100 * w.hs / w.kills, 0)}%)` +
      `${w.shots ? ` · ${w.hits} impactos de ${w.shots} disparos` : ""}">` +
      `<div class="name">${weaponIcon(w.weapon)}<span>${esc(weaponName(w.weapon))}</span></div>` +
      `<div class="track"><div class="fill" style="width:${(100 * w.kills / max).toFixed(1)}%"></div></div>` +
      `<div class="val">${w.kills}</div>` +
      `<div class="val hs">${w.hs}</div>` +
      `<div class="val acc">${w.acc == null ? "—" : fmt(w.acc, 1) + "%"}</div></div>`).join("") + `</div>`;
}

// ---------- Lista de partidas ----------
async function loadMatches() {
  const ms = await api("/api/matches?" + qs());
  $("#matchCount").textContent = ms.length ? ms.length + " partidas" : "";
  if (!ms.length) {
    $("#matches").innerHTML = `<div class="empty">Aún no hay partidas. Juega con la app abierta (GSI) o pulsa «Buscar demos nuevas».</div>`;
    return;
  }
  $("#matches").innerHTML = `<table><thead><tr><th>Fecha</th><th>Mapa</th><th>Modo</th><th></th><th class="n">Marcador</th><th class="n">K</th><th class="n">D</th><th class="n">A</th><th class="n">ADR</th><th class="n">HS%</th><th class="n">Rating</th><th class="n">Rango</th><th>Fuente</th></tr></thead><tbody>` +
    ms.map(m => {
      const adr = m.damage != null && m.rounds ? m.damage / m.rounds : null;
      const hs = m.hs_kills != null && m.kills ? 100 * m.hs_kills / m.kills : null;
      const pd = m.premier_new && m.premier_old ? m.premier_new - m.premier_old : null;
      const st = m.status === "live" ? `<span class="res live">EN VIVO</span>` : m.status === "incomplete" ? `<span class="tag">incompleta</span>` : `<span class="res ${m.result}">${resLabel(m.result)}</span>`;
      return `<tr class="click" data-id="${m.id}"><td>${date(m.played_at)}</td><td>${esc(MAPS(m.map))}</td><td>${esc(MODES[m.mode] || m.mode || "")}</td><td>${st}</td>` +
        `<td class="n">${m.my_score}–${m.enemy_score}</td><td class="n">${m.kills}</td><td class="n">${m.deaths}</td><td class="n">${m.assists}</td>` +
        `<td class="n">${fmt(adr, 1)}</td><td class="n">${fmt(hs, 0)}</td><td class="n">${ratingNum(m.rating, m.rating_est != null)}</td>` +
        `<td class="n">${rankCell(m)}</td>` +
        `<td><span class="tag">${SOURCES[m.source] || m.source}</span>${m.has_banned ? ` <span class="tag down" title="Un jugador de esta partida fue baneado">VAC</span>` : ""}</td></tr>`;
    }).join("") + `</tbody></table>`;
  $("#matches").querySelectorAll("tr[data-id]").forEach(tr => tr.onclick = () => openMatch(+tr.dataset.id));
  fitMatchList();
}
// La lista muestra 15 partidas; el resto, con la barra de desplazamiento de dentro
const VISIBLE_MATCHES = 15;
function fitMatchList() {
  const box = $("#matches"), head = box.querySelector("thead"), rows = box.querySelectorAll("tbody tr");
  if (!head || !rows.length || !box.offsetParent) return; // sección plegada: se ajusta al abrirla
  box.classList.toggle("scrolling", rows.length > VISIBLE_MATCHES); // primero el estilo compacto, luego medir
  let h = head.offsetHeight;
  rows.forEach((r, i) => { if (i < VISIBLE_MATCHES) h += r.offsetHeight; });
  box.style.maxHeight = rows.length > VISIBLE_MATCHES ? h + 2 + "px" : "";
}

// ---------- Detalle de partida ----------
async function openMatch(id) {
  const d = await api("/api/match/" + id), m = d.match;
  const adr = m.damage != null && m.rounds ? m.damage / m.rounds : null;
  const kast = m.kast_rounds != null && m.rounds ? 100 * m.kast_rounds / m.rounds : null;
  const half = m.rounds > 24 ? 12 : 12; // MR12
  const rounds = d.rounds.map((r, i) => {
    const c = r.won == null ? "U" : r.won ? "W" : "L";
    const sideCh = i > 0 && r.my_side && d.rounds[i - 1].my_side && r.my_side !== d.rounds[i - 1].my_side;
    return `<div class="rnd ${c}${sideCh ? " half" : ""}" title="Ronda ${r.num} · ${r.my_side || "?"} · ${c === "W" ? "ganada" : c === "L" ? "perdida" : "?"}${r.reason ? " (" + r.reason.replace(/_/g, " ") + ")" : ""} · ${r.kills} kills${r.damage != null ? " · " + r.damage + " daño" : ""}${r.died ? " · muerto" : " · sobreviviste"}"><span class="k">${r.kills || ""}</span><span>${r.died ? "✝" : ""}</span></div>`;
  }).join("");
  const kp = [
    ["K / D / A", `${m.kills} / ${m.deaths} / ${m.assists}`],
    ["Rating", m.rating_est != null ? `≈${fmt(m.rating, 2)} <small class="muted" title="Sin demo: rating 3.0 estimado con el marcador (bajas, muertes, asistencias, ADR, rondas de varias bajas, clutches, MVP y resultado). Suele fallar ±0,05.">estimado</small>`
      : m.rating_t != null || m.rating_ct != null ? `${fmt(m.rating, 2)} <small class="muted" title="Rating 3.0 solo con tus rondas de cada lado">T ${fmt(m.rating_t, 2)} · CT ${fmt(m.rating_ct, 2)}</small>` : fmt(m.rating, 2)],
    ["ADR", fmt(adr, 1)],
    ["HS %", m.hs_kills != null && m.kills ? fmt(100 * m.hs_kills / m.kills, 0) + "%" : "—"], ["KAST", kast != null ? fmt(kast, 0) + "%" : "—"],
    ["Daño utilidad", m.utility_damage ?? "—"], ["Enemigos cegados", m.enemies_flashed ?? "—"],
    ["Duelos iniciales", m.opening_kills != null ? `${m.opening_kills} – ${m.opening_deaths}` : "—"],
    ["MVPs", m.mvps], ["2K · 3K · 4K · Ace", m.k2 != null ? `${m.k2} · ${m.k3} · ${m.k4} · ${m.k5}` : "—"],
  ];
  const team = (mine) => {
    const ps = d.players.filter(p => !!p.my_team === mine);
    if (!ps.length) return "";
    return `<div class="team-title">${mine ? "Tu equipo" : "Rivales"}</div><div class="table-wrap"><table><thead><tr><th>Jugador</th><th class="n">K</th><th class="n">D</th><th class="n">A</th><th class="n">HS%</th><th class="n">ADR</th><th class="n">KAST</th><th class="n">Rating</th><th class="n">Premier</th></tr></thead><tbody>` +
      ps.map(p => `<tr class="${p.is_me ? "me" : ""}"><td>${esc(p.name)}</td><td class="n">${p.kills}</td><td class="n">${p.deaths}</td><td class="n">${p.assists}</td><td class="n">${p.kills ? fmt(100 * p.hs_kills / p.kills, 0) : 0}</td><td class="n">${fmt(p.adr, 1)}</td><td class="n">${fmt(p.kast, 0)}%</td><td class="n">${fmt(p.rating, 2)}</td><td class="n">${p.premier ?? "—"}</td></tr>`).join("") +
      `</tbody></table></div>`;
  };
  const pd = m.premier_new && m.premier_old ? m.premier_new - m.premier_old : null;
  $("#detailBody").innerHTML = `
    <div class="dhead"><div>
      <h3>${esc(MAPS(m.map))} · <span class="${m.result === "W" ? "up" : m.result === "L" ? "down" : ""}">${m.my_score} – ${m.enemy_score}</span></h3>
      <div class="sub">${esc(MODES[m.mode] || m.mode || "")} · ${date(m.played_at)}${m.premier_new ? ` · Premier ${m.premier_new}${pd != null ? ` (<span class="${pd >= 0 ? "up" : "down"}">${pd >= 0 ? "+" : ""}${pd}</span>)` : ""}` : ""}</div>
    </div><button class="close" onclick="this.closest('dialog').close()">✕</button></div>
    <div class="mini-kpis">${kp.map(([l, v]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div></div>`).join("")}</div>
    ${d.rounds.length ? `<h2>Rondas <small class="tag">número = tus kills · ✝ = moriste · pasa el ratón para detalles</small></h2><div class="rounds">${rounds}</div>` : ""}
    ${team(true)}${team(false)}
    ${d.weapons.length ? `<div class="team-title">Tus kills por arma</div><div>${d.weapons.map(w => `<span class="tag">${esc(w.weapon)} ${w.kills}${w.hs ? ` (${w.hs} hs)` : ""}</span>`).join(" ")}</div>` : ""}
    ${!d.players.length ? `<p class="s" style="color:var(--muted)">${m.source === "csstats" ? "Partida importada de csstats.gg (solo tus números)." : "Partida registrada en vivo."} Importa su demo para ver el marcador de los 10 jugadores, rondas y KAST.</p>` : ""}
    ${m.external_id ? `<p style="color:var(--muted);font-size:calc(12px * var(--fs))">csstats.gg · rating ${fmt(m.csstats_rating, 2)} · clutches ganados ${m.clutch_won ?? "—"} · partida ${esc(m.external_id)}</p>` : ""}
    <div id="heatBox"></div>
    <p class="detail-actions"><button class="btn" id="cardMatch" title="Descargar una imagen de esta partida para compartirla">Tarjeta PNG</button>
      ${m.demo_file ? `<button class="btn" id="postMatch">Ver informe post-partida</button><button class="btn" id="playsMatch" title="Todas las jugadas de esta partida en el Buscador de jugadas">Jugadas de esta partida</button>` : ""}${window.Discord ? Discord.button("dcMatch", "btn") : ""}
      <button class="btn danger" id="delMatch">Eliminar partida</button></p>`;
  $("#cardMatch").onclick = () => typeof exportMatchCard === "function" && exportMatchCard(d);
  const pm = $("#postMatch"); if (pm) pm.onclick = () => { $("#detail").close(); typeof openPostmatch === "function" && openPostmatch(id); };
  const dm = $("#dcMatch"); if (dm) dm.onclick = () => Discord.sendMatch(id);
  const pj = $("#playsMatch"); if (pj) pj.onclick = () => { $("#detail").close(); typeof openBuscador === "function" && openBuscador({ mid: id, who: "all", label: `${MAPS(m.map)} ${m.my_score}–${m.enemy_score}` }); };
  if (m.demo_file || String(m.source).includes("gsi")) loadSpatial(id, d);
  else $("#heatBox").innerHTML = `<p style="color:var(--muted);font-size:calc(13px * var(--fs));margin-top:14px">Mapas de calor y puntería: descarga la demo de esta partida en CS2 (Ver → Tus partidas) y se analizará sola.</p>`;
  $("#delMatch").onclick = async () => {
    if (!confirm("¿Eliminar esta partida de tus estadísticas?")) return;
    await api("/api/match/" + id, { method: "DELETE" });
    $("#detail").close(); refresh();
  };
  $("#detail").showModal();
}

// ---------- Mapas de calor y puntería (desde la demo) ----------
const UTIL = { smoke: ["Humo", "#b9b4c7"], flash: ["Flash", "#fff3a3"], he: ["HE", "#ff5c5c"], molotov: ["Molotov", "#ff9f2e"] };
const UTIL_R = { smoke: 144, molotov: 120 }; // radio aprox. en unidades del juego
// Color del tema (Apariencia) como [r, g, b], para dibujar en canvas
function themeRGB(name) { const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim().split(/[\s,]+/).map(Number); return v.length === 3 && v.every(n => n >= 0) ? v : [199, 125, 255]; }
const sideColor = s => s === "T" ? "#f0a83a" : s === "CT" ? "#5aa2ff" : `rgb(${themeRGB("--neon-rgb")})`;

/* Componente de mapa de calor.
   s:   {map, layers, scale, kills[], utility[]}
   cfg: {whoOptions (html), match(rec, role, who) -> bool, name(rec, role) -> string, extra(rec) -> string} */
function heatView(root, s, cfg) {
  const st = { mode: "kills", who: "me", side: "", view: "points", util: "", layer: "", pts: [], img: new Image(), sel: new Set() };
  root.innerHTML = `
    <div class="heat-controls">
      <div class="seg h-mode"><button data-v="kills" class="on">Kills</button><button data-v="deaths">Muertes</button>${s.utility.length ? `<button data-v="util">Utilidad</button>` : ""}${s.positions?.length ? `<button data-v="pos" title="Por dónde te mueves (muestras cada pocos segundos)">Posición</button>` : ""}</div>
      <label>Jugador <select class="h-who">${cfg.whoOptions}</select></label>
      <label>Lado <select class="h-side"><option value="">T y CT</option><option value="T">T</option><option value="CT">CT</option></select></label>
      <label class="h-utilL" hidden>Granada <select class="h-util"><option value="">Todas</option>${Object.entries(UTIL).map(([k, [n]]) => `<option value="${k}">${n}</option>`).join("")}</select></label>
      ${s.layers.length > 1 ? `<label>Piso <select class="h-layer"><option value="">Superior</option><option value="lower">Inferior</option></select></label>` : ""}
      <div class="seg h-view"><button data-v="points" class="on">Puntos</button><button data-v="heat">Calor</button></div>
    </div>
    <div class="h-rounds"></div>
    <div class="heat-grid">
      <div class="heat-canvas"><canvas class="h-cv" width="1024" height="1024"></canvas></div>
      <div><div class="heat-legend h-legend"></div><div class="heat-stats h-stats"></div></div>
    </div>`;
  const q = sel => root.querySelector(sel), cv = q(".h-cv");
  const radarUrl = () => `/api/radar/${encodeURIComponent(s.map)}${st.layer ? "?layer=" + st.layer : ""}`;
  st.img.onload = draw; st.img.src = radarUrl();
  const segs = (sel, key) => q(sel).onclick = e => {
    const b = e.target.closest("button"); if (!b) return;
    st[key] = b.dataset.v; q(sel).querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    q(".h-utilL").hidden = st.mode !== "util"; draw();
  };
  segs(".h-mode", "mode"); segs(".h-view", "view");
  q(".h-who").onchange = e => { st.who = e.target.value; draw(); };
  q(".h-side").onchange = e => { st.side = e.target.value; draw(); };
  q(".h-util").onchange = e => { st.util = e.target.value; draw(); };
  if (q(".h-layer")) q(".h-layer").onchange = e => { st.layer = e.target.value; st.img.src = radarUrl(); };

  // Fila de rondas: clic para resaltar (varias a la vez); el resto se difumina
  const rounds = cfg.rounds || [];
  function renderRounds() {
    const box = q(".h-rounds");
    if (!rounds.length) { box.innerHTML = ""; return; }
    const sided = rounds.some(r => r.side);
    const cell = (r, i) => {
      const res = r.won == null ? "U" : r.won ? "W" : "L";
      const half = i > 0 && r.side && rounds[i - 1].side && r.side !== rounds[i - 1].side;
      const tip = `Ronda ${r.num}${r.side ? " · " + r.side : ""}${r.won != null ? (r.won ? " · ganada" : " · perdida") : ""}${r.kills != null ? ` · ${r.kills} kills` : ""}${r.died ? " · moriste" : ""}`;
      return `<button class="hr ${sided ? res : "U"}${st.sel.has(r.num) ? " on" : ""}${half ? " half" : ""}" data-r="${r.num}" title="${tip}">${r.num}${r.kills ? `<small>${"•".repeat(Math.min(r.kills, 5))}</small>` : ""}</button>`;
    };
    const blank = (r, i) => `<span class="hr-gap${i > 0 && r.side && rounds[i - 1].side && r.side !== rounds[i - 1].side ? " half" : ""}"></span>`;
    const row = (label, fn) => `<div class="hr-row"><span class="hr-label${label ? " side-" + label : ""}">${label || "Ronda"}</span>${rounds.map(fn).join("")}</div>`;
    box.innerHTML = (sided
      ? row("T", (r, i) => r.side === "T" ? cell(r, i) : blank(r, i)) + row("CT", (r, i) => r.side === "CT" ? cell(r, i) : blank(r, i))
      : row("", cell)) +
      `<div class="hr-help">${st.sel.size ? `Resaltando ronda${st.sel.size > 1 ? "s" : ""} ${[...st.sel].sort((a, b) => a - b).join(", ")} · <button class="linkbtn h-clear">ver todas</button>` : "Haz clic en una o varias rondas para resaltar sus kills"}</div>`;
    box.querySelectorAll(".hr").forEach(b => b.onclick = () => {
      const n = +b.dataset.r; st.sel.has(n) ? st.sel.delete(n) : st.sel.add(n); renderRounds(); draw();
    });
    const c = box.querySelector(".h-clear"); if (c) c.onclick = () => { st.sel.clear(); renderRounds(); draw(); };
  }
  renderRounds();

  function draw() {
    const g = cv.getContext("2d"), L = st.layer, extra = cfg.extra || (() => "");
    g.clearRect(0, 0, 1024, 1024);
    if (st.img.complete && st.img.naturalWidth) g.drawImage(st.img, 0, 0, 1024, 1024);
    g.fillStyle = "rgba(11,7,18,.45)"; g.fillRect(0, 0, 1024, 1024);
    const pts = []; let legend = "", stats = "";
    if (st.mode === "kills" || st.mode === "deaths") {
      const K = st.mode === "kills";
      const list = s.kills.filter(k => K ? (k.a && !k.tk && cfg.match(k, "a", st.who) && (!st.side || k.as_ === st.side) && k.al === L)
                                         : (cfg.match(k, "v", st.who) && (!st.side || k.vs === st.side) && k.vl === L));
      list.forEach(k => pts.push({ r: k.r, x: K ? k.ax : k.vx, y: K ? k.ay : k.vy, c: K ? sideColor(k.as_) : "#ff4d5e",
        ox: K ? k.vx : k.ax, oy: K ? k.vy : k.ay,
        info: `${extra(k)}Ronda ${k.r} · ${esc(cfg.name(k, "a") || (k.v ? "rival" : "mundo"))} ➜ ${esc(cfg.name(k, "v") || "rival")}${k.w ? " · " + wIcon(k.w) : ""}${k.hs ? " · HS" : ""}` }));
      legend = K ? `<span class="lg"><i style="background:#f0a83a"></i>Desde T</span><span class="lg"><i style="background:#5aa2ff"></i>Desde CT</span><span class="lg"><i style="background:rgba(255,255,255,.35)"></i>Línea hasta la víctima</span>`
                 : `<span class="lg"><i style="background:#ff4d5e"></i>Dónde murió</span><span class="lg"><i style="background:rgba(255,255,255,.35)"></i>Línea desde el asesino</span>`;
      stats = `<b>${list.length}</b> ${K ? "kills" : "muertes"}${K ? ` · ${list.filter(k => k.hs).length} HS` : ""}`;
      if (K && list.length) {
        const w = {}; list.forEach(k => w[k.w] = (w[k.w] || 0) + 1);
        stats += `<div class="wi-list">${Object.entries(w).sort((a, b) => b[1] - a[1]).slice(0, 5).map(([n, c]) => `<span class="wi-item">${wIcon(n) || esc(n)}<b>${c}</b></span>`).join("")}</div>`;
      }
    } else if (st.mode === "pos") {
      const list = (s.positions || []).filter(p => cfg.match(p, "p", st.who) && (!st.side || p.s === st.side) && p.l === L);
      list.forEach(p => pts.push({ r: p.r, x: p.x, y: p.y, c: sideColor(p.s), small: true, info: `${extra(p)}Ronda ${p.r} · ${esc(cfg.name(p, "p") || "?")} (${p.s || "?"})` }));
      legend = `<span class="lg"><i style="background:#f0a83a"></i>Como T</span><span class="lg"><i style="background:#5aa2ff"></i>Como CT</span>`;
      stats = `<b>${list.length}</b> muestras de posición<br><span style="color:var(--muted)">Usa la vista «Calor» para ver por dónde pasas más tiempo.</span>`;
    } else {
      const list = s.utility.filter(u => cfg.match(u, "p", st.who) && (!st.side || u.s === st.side) && (!st.util || u.k === st.util) && u.l === L);
      list.forEach(u => pts.push({ r: u.r, x: u.x, y: u.y, c: UTIL[u.k][1], u,
        info: `${extra(u)}Ronda ${u.r} · ${UTIL[u.k][0]} de ${esc(cfg.name(u, "p") || "?")}${u.k === "flash" ? ` · ${u.en} enemigos cegados${u.tm ? `, ${u.tm} compañeros` : ""}` : ""}${u.dmg ? ` · ${u.dmg} de daño` : ""}` }));
      legend = Object.entries(UTIL).map(([k, [n, c]]) => `<span class="lg"><i style="background:${c}"></i>${n}</span>`).join("");
      const by = k => list.filter(u => u.k === k), fl = by("flash"), he = by("he"), mo = by("molotov");
      stats = `<b>${list.length}</b> granadas · ${by("smoke").length} humos · ${fl.length} flashes · ${he.length} HE · ${mo.length} molotovs` +
        (fl.length ? `<br>Flashes: <b>${fl.reduce((a, u) => a + u.en, 0)}</b> enemigos cegados (${fmt(fl.reduce((a, u) => a + u.bs, 0), 1)} s), ${fl.reduce((a, u) => a + u.tm, 0)} compañeros` : "") +
        (he.length || mo.length ? `<br>Daño: HE <b>${he.reduce((a, u) => a + (u.dmg || 0), 0)}</b> · molotov <b>${mo.reduce((a, u) => a + (u.dmg || 0), 0)}</b>` : "");
    }
    const sel = st.sel.size > 0;
    const active = sel ? pts.filter(p => st.sel.has(p.r)) : pts;
    const faded = sel ? pts.filter(p => !st.sel.has(p.r)) : [];
    st.pts = active;
    if (sel) stats += `<br><span class="hr-stat">Ronda${st.sel.size > 1 ? "s" : ""} ${[...st.sel].sort((a, b) => a - b).join(", ")}: <b>${active.length}</b> ${st.mode === "kills" ? "kills" : st.mode === "deaths" ? "muertes" : st.mode === "pos" ? "muestras" : "granadas"}</span>`;
    if (st.view === "heat") drawDensity(g, active);
    else {
      const dot = pts.length > 150 ? 6 : 9;
      // Rondas no seleccionadas: difuminadas, sin líneas, por debajo
      g.globalAlpha = .16;
      faded.forEach(p => { g.fillStyle = p.c; g.beginPath(); g.arc(p.x, p.y, p.small ? 4 : dot - 2, 0, 7); g.fill(); });
      g.globalAlpha = 1;
      active.forEach(p => {
        if (sel && !p.small) { g.shadowColor = p.c; g.shadowBlur = 18; }
        if (p.ox != null) {
          g.strokeStyle = "rgba(255,255,255,.28)"; g.lineWidth = 2; g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(p.ox, p.oy); g.stroke();
          g.fillStyle = "rgba(255,255,255,.55)"; g.beginPath(); g.arc(p.ox, p.oy, 4, 0, 7); g.fill();
        }
        if (p.u && UTIL_R[p.u.k]) {
          g.fillStyle = p.u.k === "smoke" ? "rgba(200,195,215,.22)" : "rgba(255,140,40,.22)";
          g.beginPath(); g.arc(p.x, p.y, UTIL_R[p.u.k] / (s.scale || 5), 0, 7); g.fill();
        }
        if (p.small) { g.globalAlpha = .55; g.fillStyle = p.c; g.beginPath(); g.arc(p.x, p.y, 4, 0, 7); g.fill(); g.globalAlpha = 1; return; }
        g.fillStyle = p.c; g.strokeStyle = "#0b0712"; g.lineWidth = 3;
        g.beginPath(); g.arc(p.x, p.y, sel ? dot + 3 : dot, 0, 7); g.fill(); g.shadowBlur = 0; g.stroke();
        if (sel && p.r != null) {  // número de ronda junto al punto
          g.font = "bold 22px system-ui, sans-serif"; g.lineWidth = 5; g.strokeStyle = "#0b0712"; g.fillStyle = "#fff";
          g.strokeText(p.r, p.x + 14, p.y - 10); g.fillText(p.r, p.x + 14, p.y - 10);
        }
      });
      g.shadowBlur = 0;
    }
    q(".h-legend").innerHTML = st.view === "heat" ? `<span class="lg"><i style="background:linear-gradient(90deg,rgb(var(--acc2-rgb) / .45),var(--accent),#fff)"></i>Pocas → muchas</span>` : legend;
    q(".h-stats").innerHTML = pts.length ? stats : "Sin datos con estos filtros.";
  }

  const tip = $("#tip");
  cv.onmousemove = e => {
    if (st.view !== "points") { tip.hidden = true; return; }
    const r = cv.getBoundingClientRect(), mx = (e.clientX - r.left) * 1024 / r.width, my = (e.clientY - r.top) * 1024 / r.height;
    let best = null, bd = 18 * 1024 / r.width;
    st.pts.forEach(p => { const dd = Math.hypot(p.x - mx, p.y - my); if (dd < bd) { bd = dd; best = p; } });
    if (!best) { tip.hidden = true; return; }
    tip.hidden = false; tip.innerHTML = best.info;
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (e.clientY - tip.offsetHeight - 10) + "px";
  };
  cv.onmouseleave = () => tip.hidden = true;
  return { redraw: draw };
}

function drawDensity(g, pts) {
  if (!pts.length) return;
  const off = document.createElement("canvas"); off.width = off.height = 1024;
  const o = off.getContext("2d");
  pts.forEach(p => {
    const gr = o.createRadialGradient(p.x, p.y, 0, p.x, p.y, 42);
    gr.addColorStop(0, "rgba(0,0,0,.35)"); gr.addColorStop(1, "rgba(0,0,0,0)");
    o.fillStyle = gr; o.beginPath(); o.arc(p.x, p.y, 42, 0, 7); o.fill();
  });
  const img = o.getImageData(0, 0, 1024, 1024), a = img.data;
  let max = 0; for (let i = 3; i < a.length; i += 4) if (a[i] > max) max = a[i];
  const a2 = themeRGB("--acc2-rgb"), stops = [a2.map(x => Math.round(x * .43)), a2, themeRGB("--neon-rgb"), [255, 255, 255]];
  for (let i = 0; i < a.length; i += 4) {
    const v = a[i + 3] / (max || 1); if (!v) continue;
    const f = v * (stops.length - 1), j = Math.min(stops.length - 2, Math.floor(f)), t = f - j;
    for (let c = 0; c < 3; c++) a[i + c] = stops[j][c] + (stops[j + 1][c] - stops[j][c]) * t;
    a[i + 3] = Math.min(235, 60 + v * 200);
  }
  o.putImageData(img, 0, 0);
  g.drawImage(off, 0, 0);
}

const AIM_NOTE = `Precisión = impactos / disparos. A la vista = precisión contando solo los disparos hechos con un rival a la vista (sin humos ni prefires; como Leetify). 1ª bala = acierto del primer disparo tras 0,4 s sin disparar. Ráfaga = aciertos desde la 4.ª bala de cada ráfaga (control del retroceso). Quieto = balas de rifle con un rival a la vista disparadas casi parado (counter-strafe: por debajo del 34 % de la velocidad del arma). Kills de 1 bala = kills sin impactos previos a la víctima. Daño = tiempo desde que aparece el rival hasta que le haces daño (media sin extremos; menos de 1 s). TTK = tiempo mediano desde el primer impacto hasta la kill en el resto de duelos. Mira = grados entre tu mira y el rival en el momento en que aparece (mediana; menos es mejor). La demo marca qué rivales ve cada jugador cada medio segundo: por eso daño y mira son estimaciones.`;
const aimCol = (v, suf = "", dec = 1) => v == null ? "—" : fmt(v, dec) + suf;
const aimCells = a => `<td class="n">${a.shots ?? "—"}</td><td class="n">${aimCol(a.acc, "%")}</td><td class="n">${aimCol(a.sacc, "%", 0)}</td><td class="n">${aimCol(a.first_acc, "%")}</td>` +
  `<td class="n">${aimCol(a.spray, "%", 0)}</td><td class="n">${aimCol(a.hs_hits, "%")}</td><td class="n">${aimCol(a.still, "%", 0)}</td><td class="n">${aimCol(a.onetap, "%", 0)}</td>` +
  `<td class="n">${a.ttd == null ? "—" : Math.round(a.ttd) + " ms"}</td><td class="n">${a.ttk == null ? "—" : a.ttk + " ms"}</td><td class="n">${aimCol(a.xhair, "°")}</td>`;
const AIM_HEAD = `<th class="n">Disparos</th><th class="n">Precisión</th><th class="n" title="Precisión con un rival a la vista">A la vista</th><th class="n">1ª bala</th><th class="n" title="Aciertos desde la 4.ª bala de cada ráfaga">Ráfaga</th><th class="n">Impactos cabeza</th><th class="n" title="Balas de rifle con un rival a la vista, casi parado">Quieto</th><th class="n">Kills de 1 bala</th><th class="n" title="Desde que aparece el rival hasta que le haces daño">Daño</th><th class="n">TTK</th><th class="n" title="Grados entre tu mira y el rival cuando aparece">Mira</th>`;
const GROUPS = { head: "cabeza", chest: "pecho", stomach: "estómago", arms: "brazos", legs: "piernas", other: "otros" };

const roundsOf = d => d.rounds.map(r => ({ num: r.num, side: r.my_side, won: r.won, kills: r.kills, died: r.died }));

// Detalle de una partida
async function loadSpatial(id, d, box = $("#heatBox")) {
  box.innerHTML = `<div class="heat-loading">Analizando la demo (posiciones, granadas y disparos)…</div>`;
  const r = await fetch(`/api/match/${id}/spatial`), s = await r.json();
  if (r.status === 404) { box.innerHTML = `<p style="color:var(--muted);font-size:calc(13px * var(--fs));margin-top:14px">${esc(s.error)}</p>`; return; }
  if (!r.ok) { box.innerHTML = `<p class="err">${esc(s.error || "No se pudo analizar la demo")}</p>`; return; }
  const me = d.match.my_steamid, names = { ...s.players };
  d.players.forEach(p => names[p.steamid] = p.name);
  const mine = new Set(d.players.filter(p => p.my_team).map(p => p.steamid));
  if (s.source === "gsi") {
    // Registrado en vivo: solo tu jugador
    const a = s.aim[me] || {};
    box.innerHTML = `<h2 style="margin-top:20px">Mapa de calor <small class="tag">registrado en vivo</small></h2>
      <p class="aim-note" style="margin-top:0">Mientras juegas CS2 solo envía tus datos: tus kills, muertes, posiciones y disparos. Importa la demo de esta partida para ver granadas, impactos y a los demás jugadores.</p>
      <div class="h-root"></div>
      <h2 style="margin-top:20px">Tus disparos</h2>
      <div class="mini-kpis"><div class="kpi"><div class="l">Balas disparadas</div><div class="v">${a.shots ?? "—"}</div></div>
        <div class="kpi"><div class="l">Kills</div><div class="v">${a.kills ?? 0}</div></div>
        <div class="kpi"><div class="l">Kills con HS</div><div class="v">${a.hs_kills != null ? fmt(a.hs_kills, 0) + "%" : "—"}</div></div>
        <div class="kpi"><div class="l">Balas por kill</div><div class="v">${a.shots && a.kills ? fmt(a.shots / a.kills, 1) : "—"}</div></div></div>
      ${Object.keys(a.weapons || {}).length ? `<div>${Object.entries(a.weapons).sort((x, y) => y[1] - x[1]).map(([w, n]) => `<span class="tag wi-item">${wIcon(w) || esc(w)}<b>${n}</b></span>`).join(" ")}</div>` : ""}`;
    heatView(box.querySelector(".h-root"), s, {
      whoOptions: `<option value="me">Tú</option>`, match: () => true, name: (rec, role) => names[rec[role]],
      rounds: roundsOf(d),
    });
    return;
  }
  box.innerHTML = `<h2 style="margin-top:20px">Mapa de calor</h2><div class="h-root"></div>
    <h2 style="margin-top:20px">Puntería</h2><div class="table-wrap aim-table"></div><p class="aim-note">${AIM_NOTE}</p>`;
  heatView(box.querySelector(".h-root"), s, {
    whoOptions: `<option value="me">Tú</option><option value="team">Tu equipo</option><option value="enemy">Rivales</option><option value="all">Todos</option>` +
      d.players.map(p => `<option value="${p.steamid}">${esc(p.name)}${p.is_me ? " (tú)" : ""}</option>`).join(""),
    match: (rec, role, who) => {
      const sid = rec[role];
      return who === "all" ? true : who === "me" ? sid === me : who === "team" ? mine.has(sid) : who === "enemy" ? !mine.has(sid) : sid === who;
    },
    name: (rec, role) => names[rec[role]],
    rounds: roundsOf(d),
  });
  const rows = d.players.map(p => ({ p, a: s.aim[p.steamid] || {} }))
    .sort((x, y) => (y.p.my_team - x.p.my_team) || ((y.p.rating || 0) - (x.p.rating || 0)));
  box.querySelector(".aim-table").innerHTML = `<table><thead><tr><th>Jugador</th><th class="n">Rating</th>${AIM_HEAD}</tr></thead><tbody>` +
    rows.map(({ p, a }) => `<tr class="${p.is_me ? "me" : ""}" title="${I18N.t("Impactos")}: ${Object.entries(a.groups || {}).map(([k, v]) => I18N.t(GROUPS[k] || k) + " " + v).join(", ")}">` +
      `<td>${p.my_team ? "" : '<span class="tag">rival</span> '}${esc(p.name)}</td><td class="n">${fmt(p.rating, 2)}</td>${aimCells(a)}</tr>`).join("") + `</tbody></table>`;
}

// Sección principal: eliges una partida y ves su mapa de calor + tu puntería partida a partida
const matchLabel = m => `${date(m.played_at)} · ${MAPS(m.map)} · ${m.status === "live" ? "EN VIVO" : resLabel(m.result)} ${m.my_score}–${m.enemy_score}${m.kind === "gsi" ? " (en vivo, solo tus datos)" : ""}`;
async function selectHeatMatch(id) {
  const sel = $("#haMatch"); if (sel) sel.value = String(id);
  const body = $("#heatAll .ha-body"); if (!body) return;
  try { localStorage.setItem("cs2fp.heatMatch", id); } catch { }
  const d = await api("/api/match/" + id);
  await loadSpatial(id, d, body);
}
async function loadHeatAll() {
  const box = $("#heatAll");
  const keep = $("#haMatch")?.value;
  if (!keep) box.innerHTML = `<div class="heat-loading">Buscando tus partidas con demo…</div>`;
  const s = await api("/api/heat");
  if (!s.matches?.length) { box.innerHTML = `<div class="empty">Aún no tienes demos. La app las descarga sola desde Steam (⚙ Configuración) o puedes bajarlas en CS2 (Ver → Tus partidas).</div>`; return; }
  let saved = keep; try { saved = saved || localStorage.getItem("cs2fp.heatMatch"); } catch { }
  const current = s.matches.some(m => String(m.id) === String(saved)) ? saved : s.matches[0].id;
  box.innerHTML = `
    <div class="heat-controls">
      <label>Partida <select id="haMatch">${s.matches.map(m => `<option value="${m.id}">${esc(matchLabel(m))}</option>`).join("")}</select></label>
      <span class="tag">${s.matches.length} partidas con mapa de calor</span>
    </div>
    <div class="ha-body"></div>
    <h2 style="margin-top:22px">Tu puntería partida a partida</h2>
    <div class="table-wrap" id="aimTrend"></div><p class="aim-note">${AIM_NOTE} Haz clic en una fila para ver el mapa de calor de esa partida.</p>`;
  $("#haMatch").onchange = e => selectHeatMatch(e.target.value);
  selectHeatMatch(current);
  // Puntería: una fila por partida (de la más reciente a la más antigua) + media
  const A = s.aim;
  const avg = k => { const v = A.map(a => a[k]).filter(x => x != null); return v.length ? v.reduce((x, y) => x + y, 0) / v.length : null; };
  const mean = { shots: Math.round(avg("shots") || 0), acc: avg("acc"), sacc: avg("sacc"), first_acc: avg("first_acc"), spray: avg("spray"),
                 hs_hits: avg("hs_hits"), still: avg("still"), onetap: avg("onetap"), ttd: avg("ttd"),
                 ttk: avg("ttk") != null ? Math.round(avg("ttk")) : null, xhair: avg("xhair") };
  $("#aimTrend").innerHTML = `<table><thead><tr><th>Fecha</th><th>Mapa</th><th></th><th class="n">Rating</th>${AIM_HEAD}</tr></thead><tbody>` +
    A.map(a => `<tr class="click" data-id="${a.id}"><td>${date(a.played_at)}${a.kind === "gsi" ? ` <span class="tag" title="Registrada en vivo: solo balas disparadas. Importa su demo para el resto.">en vivo</span>` : ""}</td><td>${esc(MAPS(a.map))}</td><td>${a.status === "live" ? `<span class="res live">EN VIVO</span>` : `<span class="res ${a.result}">${resLabel(a.result)}</span>`} ${a.my_score}–${a.enemy_score}</td><td class="n">${fmt(a.rating, 2)}</td>${aimCells(a)}</tr>`).join("") +
    `<tr class="avg"><td colspan="3"><b>Media</b></td><td class="n">${fmt(avg("rating"), 2)}</td>${aimCells(mean)}</tr></tbody></table>`;
  $("#aimTrend").querySelectorAll("tr[data-id]").forEach(tr => tr.onclick = () => {
    selectHeatMatch(+tr.dataset.id); $("#heatAll").scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

// ---------- En vivo ----------
let lastLiveId = null, lastLiveStatus = null;
async function loadPlayers(det, mid) {
  det._t = Date.now(); det._busy = true;
  try { det._fast = !!(await Jugadores.loadLive(det.querySelector(".jg"), mid))?.burst; }
  finally { det._busy = false; det._t = Date.now(); }
}
// Ayudante de economía (cs2stats/economia.py): qué comprar según tu dinero, el bonus por derrota y la ronda.
// Solo con tus datos: CS2 no manda el dinero de tus compañeros (míralo en Tab).
const ECO_TAG = { pistol: "Ronda de pistolas", eco: "Ahorra", light: "Compra justa", full: "Compra completa", all: "Gástalo todo",
  force: "Force buy", info: "Próxima ronda" };
// Frases con cifras dentro: enteras en cada idioma (el diccionario no puede casarlas por trozos)
const LX = (es, en) => window.I18N && I18N.lang === "en" ? en : es;
const trName = s => (window.I18N && I18N.t ? I18N.t(s) : s);
function ecoWhy(e) {
  const n = e.next || {};
  switch (e.why) {
    case "pistol": return LX("Chaleco y pistola de inicio, o una pistola mejor con granadas. Si perdéis, la siguiente cobráis " + cash(e.pay_loss) + ".",
      "Armor and your starting pistol, or a better pistol with grenades. If you lose, next round you get " + cash(e.pay_loss) + ".");
    case "eco_wait": return LX("Aunque perdáis, la siguiente aún no llegarías a una compra completa (" + cash(e.full_cost) + "). Junta dinero con tu equipo.",
      "Even if you lose, next round you still won't reach a full buy (" + cash(e.full_cost) + "). Save up with your team.");
    case "eco_full": return LX("Si perdéis, la siguiente podrás comprarlo todo.", "If you lose, next round you can buy everything.");
    case "ok_after": return LX("Aunque perdáis, la siguiente podrás volver a comprar.", "Even if you lose, you can buy again next round.");
    case "risky": return LX("Si perdéis, la siguiente tocará ahorrar.", "If you lose, you'll have to save next round.");
    case "kept": return LX("Ya llevas arma y chaleco: solo te faltan granadas.", "You already have a gun and armor: you only need grenades.");
    case "half_end": return LX("Última ronda de la mitad: el dinero no pasa a la otra mitad. Gástalo todo.", "Last round of the half: money doesn't carry over. Spend it all.");
    case "match_point": return LX("Si perdéis esta ronda, el rival gana la partida. Gástalo todo.", "If you lose this round, the enemy wins the match. Spend it all.");
    case "force": return LX("Quedan pocas rondas de la mitad y ahorrando no llegarías: compra lo que puedas.", "Few rounds left in the half and saving won't get you there: buy what you can.");
    case "reset": return LX("Al acabar esta ronda cambiáis de lado: el dinero vuelve a empezar.", "You switch sides after this round: money starts over.");
    case "next": return LX("Si perdéis tendrás " + cash(n.loss) + " (bonus de " + cash(e.pay_loss) + ")" + (e.plant_bonus ? ", " + cash(e.plant_bonus) + " más si plantáis" : "") + ". Si ganáis, " + cash(n.win) + " o más." +
        (n.time != null ? " Si se acaba el tiempo y sigues vivo, no cobras nada: te quedas con " + cash(n.time) + "." : ""),
      "If you lose you'll have " + cash(n.loss) + " (" + cash(e.pay_loss) + " bonus)" + (e.plant_bonus ? ", " + cash(e.plant_bonus) + " more if you plant" : "") + ". If you win, " + cash(n.win) + " or more." +
        (n.time != null ? " If time runs out and you're still alive, you get nothing: you stay at " + cash(n.time) + "." : ""));
  }
  return "";
}
function renderEco(box, e) {
  if (!box) return;
  if (!e || !e.kind) { box.hidden = true; return; }
  const items = e.items || [], total = items.reduce((a, x) => a + x.price, 0);
  const alt = e.alt && e.alt.length ? `<div class="eco-alt">${LX("O bien", "Or")}: ${e.alt.map(x => esc(trName(x.name))).join(" + ")} · ${cash(e.alt.reduce((a, x) => a + x.price, 0))}</div>` : "";
  box.hidden = false;
  box.className = "eco eco-" + e.kind;
  box.innerHTML = `<div class="eco-head"><span class="eco-tag">${ECO_TAG[e.kind] || ""}</span>
      <span class="eco-r">${LX("Ronda", "Round")} ${e.round}</span></div>
    <div class="eco-why">${esc(ecoWhy(e))}</div>
    ${items.length ? `<div class="eco-items">${items.map(x => `<span>${esc(x.name)} <b>${cash(x.price)}</b></span>`).join("")}
      <span class="eco-total">Total <b>${cash(total)}</b>${e.money - total > 0 ? ` · ${LX("te quedan", "leaves you")} ${cash(e.money - total)}` : ""}</span></div>` : ""}${alt}
    ${e.kind !== "info" && e.next ? `<div class="eco-proj"><span>${LX("Si perdéis", "If you lose")}: <b>${cash(e.next.loss)}</b></span><span>${LX("Si ganáis", "If you win")}: <b>${cash(e.next.win)}</b>+</span>${e.next.time != null ? `<span title="${LX("Siendo T, si la ronda acaba por tiempo y sigues vivo, CS2 no te paga el bonus de derrota", "As T, if the round ends on time and you're alive, CS2 doesn't pay you the loss bonus")}">${LX("Si perdéis por tiempo y sigues vivo", "If you lose on time and survive")}: <b>${cash(e.next.time)}</b></span>` : ""}</div>` : ""}`;
}
async function pollLive() {
  try {
    const l = await api("/api/live");
    const recent = l.last_update && Date.now() - new Date(l.last_update) < 60000;
    $("#gsiDot").classList.toggle("on", !!recent);
    $("#gsiTxt").textContent = recent ? "CS2 conectado" : "CS2 sin conexión";
    const el = $("#live");
    if (l.in_match && l.match) {
      const m = l.match, st = l.player?.state || {};
      el.hidden = false;
      if (el.dataset.mid !== String(m.id)) {
        el.dataset.mid = m.id;
        el.innerHTML = `<div class="live-grid"></div><div class="eco" hidden></div>
          <details class="live-players"><summary>Jugadores de la partida <small class="muted">· índice de sospecha de trampas</small></summary><div class="jg"></div></details>`;
        const det = el.querySelector(".live-players");
        det.ontoggle = () => { if (det.open) loadPlayers(det, m.id); };
      }
      // abierto, se actualiza cada 30 s (Steam se consulta como mucho cada 2 min; lo que ves por GSI, al momento).
      // Los 3 primeros minutos de la partida la app lee Steam cada segundo y aquí se refresca cada 2 s
      const det = el.querySelector(".live-players");
      if (det?.open && !det._busy && Date.now() - (det._t || 0) > (det._fast ? 2000 : 30000)
          && !det.querySelector(".jg-more:not([hidden])")) loadPlayers(det, m.id);
      el.querySelector(".live-grid").innerHTML = `
        <div><span class="res live">EN VIVO</span> <b>${esc(MAPS(m.map))}</b> · ${esc(MODES[m.mode] || m.mode || "")}
          ${l.watching ? `<span class="watching" title="Los datos de esta tarjeta siguen siendo los tuyos">👁 observando a ${esc(l.watching)}</span>` : ""}</div>
        <div class="score">${m.my_score} – ${m.enemy_score}</div>
        <div class="kpi"><div class="l">K / D / A</div><div class="v">${m.kills} / ${m.deaths} / ${m.assists}</div></div>
        <div class="kpi"><div class="l">MVPs</div><div class="v">${m.mvps}</div></div>
        <div class="kpi"><div class="l">HS</div><div class="v">${m.hs_kills ?? 0}</div></div>
        ${st.money != null ? `<div class="kpi"><div class="l">Tu dinero</div><div class="v">${cash(st.money)}</div></div>` : ""}`;
      renderEco(el.querySelector(".eco"), l.eco);
      loadMoney(); // la caja de dinero suma en directo mientras juegas
    } else { el.hidden = true; delete el.dataset.mid; }
    const key = (l.match?.id || "") + (l.match?.status || "");
    if (key !== lastLiveStatus) { lastLiveStatus = key; if (lastLiveId !== null) refresh(); lastLiveId = l.match?.id || 0; }
  } catch { }
}

// ---------- Estado / ajustes ----------
let wasScanning = false;
async function pollStatus() {
  try {
    const s = await api("/api/status");
    const sc = s.scanner;
    $("#scanTxt").textContent = sc.running ? `Analizando demo${sc.queue > 1 ? "s (" + sc.queue + ")" : ""}…` : s.pending ? `${s.pending} demo(s) nuevas` : "Demos al día";
    if (wasScanning && !sc.running) { refresh(); if (sc.last_message) toast(sc.last_message); }
    wasScanning = sc.running;
    renderAccPick(s);
    if (typeof renderXp === "function" && s.xp) renderXp(s.xp, s.active_account);
    if (typeof setLogrosBadge === "function") setLogrosBadge(curView === "logros" ? 0 : s.logros_nuevos || 0);
    if (s.aviso_jugadas) showJugadasAviso(s.aviso_jugadas);
    return s;
  } catch { }
}

// ---------- Cuenta de Steam que se ve (cada una con sus estadísticas, sin mezclarse) ----------
let accKey = null, accActive = undefined;
// El selector de arriba va oculto salvo que lo actives en Configuración → Mi cuenta (se guarda con el resto de opciones)
const ACC_HEADER = "cs2fp.accHeader";
const accHeaderOn = () => { try { return localStorage.getItem(ACC_HEADER) === "1"; } catch { return false; } };
function renderAccPick(s) {
  const el = $("#accPick"), acc = Object.entries(s.accounts || {}), n = s.account_matches || {};
  const key = JSON.stringify([s.active_account, acc, n]);
  if (key === accKey) return;
  accKey = key;
  if (accActive !== undefined && accActive !== s.active_account) {   // cambió (a mano o al entrar en CS2 con otra)
    toast(`Viendo las estadísticas de ${(s.accounts || {})[s.active_account] || "otra cuenta"}`, 4000);
    refresh();
  }
  accActive = s.active_account;
  if (!acc.length || !accHeaderOn()) { el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = `<label title="Cada cuenta tiene sus propias estadísticas: no se mezclan">Cuenta
      <select id="accSel">${acc.map(([id, nm]) => `<option value="${id}"${id === s.active_account ? " selected" : ""}>${esc(nm)} · ${n[id] || 0} partidas</option>`).join("")}</select></label>
    ${acc.length === 1 ? `<button id="accFind" class="btn ghost sm" title="Busca otras cuentas de Steam usadas en este PC">Buscar más cuentas</button>` : ""}`;
  $("#accSel").onchange = async e => {
    const r = await fetch("/api/accounts/active", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: e.target.value }) }).then(r => r.json());
    if (!r.ok) toast(r.message, 4000);
    pollStatus();
  };
  const f = $("#accFind");
  if (f) f.onclick = () => searchAccounts();
}
async function searchAccounts(manual) {
  toast("Buscando cuentas de Steam en este PC…", 2500);
  const r = await fetch("/api/accounts/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ manual: manual || "" }) }).then(r => r.json()).catch(() => ({ ok: false, message: "No se pudo buscar" }));
  toast(r.message, 6000);
  await pollStatus();
  if ($("#settings")?.open) openSettings();
  return r;
}
// ---------- Barra de progreso: procesado de la última partida ----------
let procShown = null, procHideT = null;
const procDismissed = () => { try { return localStorage.getItem("cs2fp.procDismissed"); } catch { return null; } };
async function pollProcessing() {
  let p;
  try { p = await api("/api/processing"); } catch { return; }
  const el = $("#procBar");
  if (p.show && p.failed && String(p.match_id) === procDismissed()) p = { show: false };
  if (p.show) {
    clearTimeout(procHideT); procHideT = null;
    procShown = p.match_id;
    el.hidden = false;
    el.className = "proc" + (p.failed ? " failed" : "");
    el.innerHTML = `<div class="proc-top"><span class="proc-title">Última partida · ${esc(MAPS(p.map))} ${esc(p.score)}${p.queue > 1 ? ` <span class="proc-q" title="Partidas esperando su demo; se procesan una detrás de otra">${p.queue} en cola</span>` : ""}</span>` +
      `<span class="proc-pct">${p.failed ? "" : p.pct + "%"}</span>${p.failed ? `<button class="proc-x" title="Ocultar" aria-label="Ocultar">✕</button>` : ""}</div>` +
      `<div class="proc-track"><div class="proc-fill" style="width:${p.pct}%"></div></div>` +
      `<div class="proc-step">${esc(p.step)}</div>`;
    const x = el.querySelector(".proc-x");
    if (x) x.onclick = () => { try { localStorage.setItem("cs2fp.procDismissed", String(p.match_id)); } catch { } el.hidden = true; };
  } else if (procShown != null && !procHideT && !el.hidden) {
    // Terminó: se ve completa un momento y desaparece; se recargan las estadísticas con los datos de la demo
    el.className = "proc done";
    const fill = el.querySelector(".proc-fill"); if (fill) fill.style.width = "100%";
    const pct = el.querySelector(".proc-pct"); if (pct) pct.textContent = "100%";
    const step = el.querySelector(".proc-step"); if (step) step.textContent = "Datos de la partida listos ✓";
    refresh();
    procHideT = setTimeout(() => { el.hidden = true; procShown = null; procHideT = null; }, 3000);
  } else if (!procHideT) el.hidden = true;
}

// ---------- Configuración: menú lateral por secciones ----------
const SET_PAGES = [
  { id: "cuenta", group: "", icon: "user", label: "Mi cuenta" },
  { id: "inicio", group: "", icon: "power", label: "Inicio automático" },
  { id: "movil", group: "", icon: "phone", label: "Ver en el móvil" },
  { id: "juego", group: "Juego", icon: "pulse", label: "Conexión con CS2" },
  { id: "obs", group: "Juego", icon: "screen", label: "Vista para OBS" },
  { id: "clips", group: "Juego", icon: "film", label: "Clips" },
  { id: "discord", group: "Juego", icon: "export", label: "Discord" },
  { id: "descarga", group: "Demos", icon: "download", label: "Descarga automática" },
  { id: "webapi", group: "Demos", icon: "key", label: "Steam Web API" },
  { id: "leetify", group: "Demos", icon: "key", label: "Leetify" },
  { id: "carpetas", group: "Demos", icon: "folder", label: "Carpetas y errores" },
  { id: "dinero", group: "Datos", icon: "euro", label: "Dinero en partida" },
  { id: "niveles", group: "Datos", icon: "star", label: "Niveles" },
  { id: "logros", group: "Datos", icon: "trophy", label: "Logros" },
  { id: "guardado", group: "Datos", icon: "folder", label: "Archivos guardados" },
  { id: "exportar", group: "Datos", icon: "export", label: "Exportar datos" },
  { id: "descanso", group: "Comodidades", icon: "coffee", label: "Aviso de descanso" },
  { id: "atajos", group: "Comodidades", icon: "keyboard", label: "Atajos de teclado" },
  { id: "apariencia", group: "Experiencia", icon: "palette", label: "Apariencia" },
  { id: "idioma", group: "Experiencia", icon: "globe", label: "Idioma" },
  { id: "actualizaciones", group: "Experiencia", icon: "refresh", label: "Actualizaciones" },
  { id: "acerca", group: "Experiencia", icon: "info", label: "Acerca de" },
];
let settingsPage = "cuenta";
const SET_ICONS = {
  film: '<rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="m16 10.5 5-3v9l-5-3"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-6.5 8-6.5s8 2.1 8 6.5"/>',
  power: '<path d="M12 3v8"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/>',
  pulse: '<path d="M2 12h4l3-7 5 14 3-7h5"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>',
  key: '<circle cx="8" cy="15" r="4.5"/><path d="m11.2 11.8 8.8-8.8"/><path d="m16.5 6.5 3 3"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  euro: '<path d="M18 6.5A7 7 0 1 0 18 17.5"/><path d="M4 10h10M4 14h10"/>',
  export: '<path d="M12 15V3"/><path d="m7 8 5-5 5 5"/><path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>',
  phone: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
  screen: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M7 9h4M7 12h7"/>',
  trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0z"/><path d="M8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4"/><path d="M12 13v4M9 20h6M10 17h4"/>',
  star: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.6-4.5L3 9"/><path d="M3 4v5h5"/><path d="M4 13a8 8 0 0 0 14.6 4.5L21 15"/><path d="M21 20v-5h-5"/>',
  coffee: '<path d="M4 9h13v5a6 6 0 0 1-6 6h-1a6 6 0 0 1-6-6z"/><path d="M17 11h1.5a2.5 2.5 0 0 1 0 5H17M8 2.5c-.6 1 .6 2 0 3M12 2.5c-.6 1 .6 2 0 3"/>',
  keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7 14h10"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 2-.9 2-2 0-.5-.2-.9-.5-1.3-.3-.4-.5-.8-.5-1.3 0-1.1.9-2 2-2h2.4A4.6 4.6 0 0 0 21 9.8C21 6 17 3 12 3z"/><circle cx="7.5" cy="11" r="1.2"/><circle cx="10.5" cy="7" r="1.2"/><circle cx="15.5" cy="7.5" r="1.2"/>',
};
const setIcon = n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SET_ICONS[n]}</svg>`;

// Al cambiar el tamaño de letra los botones del menú cambian de alto: la pastilla se recoloca
let setPillPlace = null;
window.addEventListener("cs2fp:theme", () => setPillPlace && setPillPlace());
window.addEventListener("resize", () => setPillPlace && setPillPlace());
function setupSettingsNav(prevScroll) {
  const body = $("#settingsBody"), nav = body.querySelector(".set-nav"), pill = nav.querySelector(".set-pill"), main = body.querySelector(".set-main");
  const place = (anim) => {
    const on = nav.querySelector(".set-item.on"); if (!on) return;
    if (!anim) pill.style.transition = "none";
    pill.style.transform = `translateY(${on.offsetTop}px)`; pill.style.height = on.offsetHeight + "px";
    if (!anim) { pill.offsetHeight; pill.style.transition = ""; }
  };
  requestAnimationFrame(() => { place(false); main.scrollTop = prevScroll; });
  setPillPlace = () => requestAnimationFrame(() => place(false));
  nav.querySelectorAll(".set-item").forEach(b => b.onclick = () => {
    if (b.dataset.pg === settingsPage) return;
    settingsPage = b.dataset.pg;
    nav.querySelectorAll(".set-item").forEach(x => x.classList.toggle("on", x === b));
    body.querySelectorAll(".set-pg").forEach(pg => {
      const show = pg.dataset.pg === settingsPage; pg.hidden = !show;
      if (show) {
        pg.classList.remove("enter"); pg.offsetWidth; pg.classList.add("enter");
        pg.addEventListener("animationend", () => pg.classList.remove("enter"), { once: true });   // libera la capa al terminar
      } else pg.classList.remove("enter");
    });
    main.scrollTop = 0; place(true);
  });
}

// ---------- Configuración → Apariencia: la página y el modo streamer están en apariencia.js ----------
function lookPageHTML() { return Look.pageHTML(); }
function setupLookPage() { Look.setup(); }

// Configuración → Ver en el móvil: abre la app en la WiFi de casa. El móvil entra con la dirección corta y un
// PIN que se escribe una sola vez; el QR queda como atajo (cs2stats/remote.py)
async function loadMobilePage(r) {
  const box = $("#mobPage"); if (!box) return;
  r = r || await api("/api/remote");
  const post = b => fetch("/api/remote", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })
    .then(async x => { const j = await x.json(); if (!x.ok) throw new Error(j.message || "No se pudo guardar"); return j; });
  if (r.here) {
    box.innerHTML = `<div class="item"><b>Ver en el móvil</b><p>Ya estás viendo la app desde el móvil. Para apagarlo o cambiar el PIN, hazlo desde el PC.</p>
      <form method="post" action="/m/salir" class="save-btns"><button class="btn ghost sm">Salir en este móvil</button></form>
      <p class="aim-note">Al salir, para volver a entrar hará falta el PIN.</p></div>
      ${window.isSecureContext ? `<div class="item" id="mvSyncBox"></div>` : `<div class="item"><b>Con el PC apagado</b>
        <p class="aim-note">Para que este móvil guarde lo que ves y te lo enseñe con el PC apagado, instala una vez el certificado de la app.</p>
        <div class="save-btns"><a class="btn sm" href="/certificado">Cómo hacerlo</a></div></div>`}`;
    if (window.Movil) Movil.renderSettings($("#mvSyncBox"));
    return;
  }
  const name = r.addrs.find(a => a.kind === "name"), ip = r.addrs.find(a => a.kind === "ip"), main = name || ip;
  const pinTxt = p => p.length === 6 ? p.slice(0, 3) + " " + p.slice(3) : p;
  const copyBtn = u => `<button class="btn ghost sm" data-copy="${esc(u)}">Copiar</button>`;
  box.innerHTML = `<div class="item"><b>Ver en el móvil</b>
      <label class="switch"><input type="checkbox" id="mobOn" ${r.on ? "checked" : ""}> Abrir la app en la red de casa para verla desde el móvil o la tablet</label>
      <p class="aim-note">El móvil tiene que estar en la misma WiFi que este PC. Para entrar hace falta el PIN: nadie más de la red puede abrir la app. CS2 y la app del PC siguen igual.</p>
      ${r.error ? `<p class="err">${esc(r.error)}</p>` : ""}
    </div>
    ${r.on && r.running ? `<div class="item mob-steps"><b>Cómo entrar desde el móvil</b>
      ${main ? `<ol class="mob-ol">
        <li><span class="mob-k">Abre esta dirección en el navegador del móvil</span>
          <div class="mob-addr"><code class="mob-url mob-secret" translate="no">${esc(main.url)}</code>${copyBtn(main.url)}</div>
          ${name && ip ? `<p class="aim-note">Si no abre, usa la de números:</p>
          <div class="mob-addr"><code class="mob-url mob-secret" translate="no">${esc(ip.url)}</code>${copyBtn(ip.url)}</div>` : ""}</li>
        <li><span class="mob-k">Escribe este PIN</span>
          <div class="mob-pinrow"><span class="mob-pin mob-secret" translate="no">${esc(pinTxt(r.pin))}</span>
            <button class="btn ghost sm" id="mobPinEdit">Cambiar PIN</button></div>
          <div class="mob-pinedit" id="mobPinBox" hidden>
            <input id="mobPinIn" inputmode="numeric" maxlength="8" autocomplete="off" placeholder="De 4 a 8 cifras">
            <button class="btn sm" id="mobPinSave">Guardar</button><button class="btn ghost sm" id="mobPinRnd">Uno al azar</button>
          </div></li>
        <li><span class="mob-k">Listo: el móvil lo recuerda</span>
          <p class="aim-note">No tendrás que volver a escribirlo. Para tenerla como una app más, usa «Añadir a pantalla de inicio» en el menú del navegador del móvil.</p></li>
      </ol>` : `<p class="err">No encuentro la dirección de este PC en la red de casa. ¿Está conectado por WiFi o cable?</p>`}
      ${r.locked ? `<p class="err">Alguien ha fallado el PIN muchas veces: la entrada con PIN está parada ${Math.ceil(r.locked / 60)} min. Si no has sido tú, cambia el PIN.</p>` : ""}
      ${r.qr ? `<details class="mob-qrbox"><summary>O entra escaneando un código QR</summary>
        <div class="mob-qr"><div class="mob-code mob-secret">${r.qr}</div>
          <div class="mob-info"><p>El código lleva la clave dentro: con él se entra sin escribir el PIN.</p>
            <div class="save-btns"><button class="btn ghost sm" id="mobCopy">Copiar enlace con la clave</button></div></div></div></details>` : ""}
      <div class="mob-foot">
        <div class="save-btns"><button class="btn ghost sm" id="mobKey">Cerrar la sesión en todos los móviles</button></div>
        <p class="aim-note">Los móviles que ya habían entrado tendrán que volver a escribir el PIN. Si crees que alguien sabe el PIN, cámbialo también.</p>
        <p class="aim-note">Si el móvil no llega a abrir la página, el Firewall de Windows puede estar bloqueándola: en «Permitir una aplicación a través del Firewall», deja pasar a Python en el tipo de red que uses (privada o pública).</p>
      </div></div>
    ${mobileHomeHTML(r, copyBtn)}${mobileAwayHTML(r, copyBtn)}<div class="item" id="mobKeysItem"></div>` : ""}`;
  mobileKeysItem();
  $("#mobOn").onchange = async e => { const x = await post({ on: e.target.checked }); toast(e.target.checked ? (x.running ? "App abierta en la red de casa" : "No se pudo abrir la app en la red") : "La app ya no se ve desde el móvil"); loadMobilePage(x); };
  box.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => navigator.clipboard.writeText(b.dataset.copy).then(() => toast("Dirección copiada")));
  const cp = $("#mobCopy"); if (cp) cp.onclick = () => navigator.clipboard.writeText(r.urls[0] || "").then(() => toast("Enlace copiado"));
  const edit = $("#mobPinEdit"), pbox = $("#mobPinBox"), pin = $("#mobPinIn");
  const savePin = async b => { try { loadMobilePage(await post(b)); toast("PIN cambiado"); } catch (e) { toast(e.message); } };
  if (edit) {
    edit.onclick = () => { pbox.hidden = !pbox.hidden; if (!pbox.hidden) pin.focus(); };
    pin.oninput = () => { pin.value = pin.value.replace(/\D/g, "").slice(0, 8); };
    pin.onkeydown = e => { if (e.key === "Enter") $("#mobPinSave").click(); };
    $("#mobPinSave").onclick = () => savePin({ pin: pin.value });
    $("#mobPinRnd").onclick = () => savePin({ pin_random: true });
  }
  const k = $("#mobKey"); if (k) k.onclick = async () => { if (!confirm("Los móviles que ya habían entrado tendrán que volver a escribir el PIN. ¿Cerrar la sesión en todos?")) return; loadMobilePage(await post({ new_key: true })); toast("Sesiones cerradas en todos los móviles"); };
  const ts = $("#mobTs"); if (ts) ts.onclick = async () => { ts.disabled = true; const x = await api("/api/remote?ts=1"); loadMobilePage(x); toast(x.away?.length ? "Tailscale conectado" : "Tailscale aún no está conectado en este PC"); };
  const hOn = $("#mobHttpsOn"); if (hOn) hOn.onclick = async () => {
    hOn.disabled = true; hOn.textContent = "Activando…";
    const x = await post({ ts_https: true }).catch(e => ({ ok: false, message: e.message }));
    if (x.ok) { toast("HTTPS activado"); return loadMobilePage(x.status); }
    hOn.disabled = false; hOn.textContent = "Activar HTTPS";
    $("#mobHttpsMsg").innerHTML = x.need
      ? `<p class="aim-note">Falta permitirlo en tu cuenta de Tailscale: abre este enlace, acepta y vuelve a pulsar «Activar HTTPS».</p>
         <a class="btn ghost sm" href="${esc(x.need)}" target="_blank" rel="noopener">Permitir HTTPS en Tailscale</a>`
      : `<p class="err">${esc(x.message || "No se pudo activar")}</p>`;
  };
  const hOff = $("#mobHttpsOff"); if (hOff) hOff.onclick = async () => {
    if (!confirm("El móvil volverá a entrar por la dirección sin candado y dejará de guardar lo que veas. ¿Quitar HTTPS?")) return;
    const x = await post({ ts_https: false }).catch(e => ({ ok: false, message: e.message }));
    toast(x.ok ? "HTTPS quitado" : (x.message || "No se pudo quitar")); if (x.status) loadMobilePage(x.status);
  };
}

// Con el PC apagado: la app firma su propio certificado para la red de casa (cs2stats/certs.py). El móvil lo instala
// una vez desde /certificado y entra por https://…:3131; con candado guarda lo que ve (static/sw.js).
function mobileHomeHTML(r, copyBtn) {
  const h = r.home; if (!h) return "";
  const setup = h.setup[0], main = h.addrs[0];
  const body = !h.running ? `<p class="err">${esc(h.error || "No se pudo abrir la dirección con candado")}</p>`
    : !main ? `<p class="err">No encuentro la dirección de este PC en la red de casa. ¿Está conectado por WiFi o cable?</p>`
    : `<p class="aim-note">El móvil puede guardar lo último que veas y enseñártelo aunque el PC esté apagado o no tengas cobertura. Safari solo lo permite con candado, así que la app crea su propio certificado para tu red de casa. Se prepara una vez y no usa nada de fuera.</p>
      <ol class="mob-ol">
        <li><span class="mob-k">En el móvil, con la WiFi de casa, abre</span>
          <div class="mob-addr"><code class="mob-url mob-secret" translate="no">${esc(setup)}</code>${copyBtn(setup)}</div>
          <p class="aim-note">Esa página te guía: descargas el certificado, lo instalas en Ajustes y le das tu confianza. Después comprueba sola si ya hay candado.</p></li>
        <li><span class="mob-k">Desde entonces, entra por la dirección con candado</span>
          <div class="mob-addr"><code class="mob-url mob-secret" translate="no">${esc(main.url)}</code>${copyBtn(main.url)}</div>
          <p class="aim-note">Añádela a la pantalla de inicio y ábrela siempre desde ese icono. En casa y con el PC encendido se actualiza; si no, enseña lo último guardado.</p></li>
      </ol>
      <details class="mob-qrbox"><summary>Qué puede hacer el certificado</summary>
        <p class="aim-note">Solo vale para nombres de casa (.local) y direcciones de red privada (192.168…, 10…, 172.16–31…): el móvil no lo aceptaría para ninguna web de internet. La clave que firma está solo en este PC.</p>
        ${h.ca ? `<p class="aim-note">Se llama «${esc(h.ca.name)}». Huella SHA-256:</p><code class="mob-fp" translate="no">${esc(h.ca.sha256)}</code>` : ""}
      </details>`;
  return `<div class="item mob-home"><b>Con el PC apagado</b>${body}</div>`;
}

// Fuera de casa: con Tailscale en el PC y en el móvil (red privada entre tus aparatos) se entra por su dirección.
// Con su HTTPS («serve») el móvil además guarda lo último que viste y lo abre con el PC apagado (static/sw.js).
// Nivel 2 del móvil sin el PC (static/movil.js): el móvil se lleva tus claves de FACEIT y Leetify
async function mobileKeysItem() {
  const box = $("#mobKeysItem"); if (!box) return;
  let st; try { st = await api("/api/movil"); } catch { box.remove(); return; }
  const any = st.faceit || st.leetify;
  box.innerHTML = `<b>Partidas nuevas sin el PC</b>
    <label class="switch"><input type="checkbox" id="mobKeysOn" ${st.keys ? "checked" : ""} ${any ? "" : "disabled"}> Dejar que el móvil consulte FACEIT y Leetify directamente cuando el PC esté apagado</label>
    <p class="aim-note">${any ? (I18N.lang === "en" ? `When it syncs, your phone keeps your ${[st.faceit && "FACEIT", st.leetify && "Leetify"].filter(Boolean).join(" and ")} keys, and with the PC off it shows your new matches, your ELO and your Premier rating. Only a phone that already signed in with the PIN gets them; you can remove them from the phone whenever you want.` : `Al sincronizar, el móvil se guarda tus claves de ${[st.faceit && "FACEIT", st.leetify && "Leetify"].filter(Boolean).join(" y ")} y con el PC apagado te enseña tus partidas nuevas, tu ELO y tu Premier. Solo las recibe un móvil que ya entró con el PIN; desde el móvil se pueden quitar cuando quieras.`)
      : "Primero pon tu clave de FACEIT (pestaña FACEIT) o de Leetify (Configuración → Leetify)."}</p>`;
  const sw = $("#mobKeysOn");
  if (sw) sw.onchange = async e => {
    const r = await fetch("/api/movil", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keys: e.target.checked }) }).then(x => x.json());
    toast(r.keys ? "Activado: el móvil se llevará las claves en la próxima sincronización" : "Desactivado: el móvil las borrará en la próxima sincronización", 5000);
  };
}

function mobileAwayHTML(r, copyBtn) {
  const ts = r.tailscale || {}, away = r.away || [], https = away.find(a => a.kind === "https");
  const addrs = away.map((a, i) => `${i ? `<p class="aim-note">Si no abre, usa la de números:</p>` : ""}
        <div class="mob-addr"><code class="mob-url mob-secret" translate="no">${esc(a.url)}</code>${copyBtn(a.url)}</div>`).join("");
  const body = https ? `<p class="aim-note">Con Tailscale conectado en el móvil, entra desde cualquier sitio (con datos o en otra WiFi) con esta dirección:</p>
      ${addrs}
      <p class="aim-note mob-good">Con candado (HTTPS): el móvil guarda lo último que veas y lo enseña aunque el PC esté apagado. Para que no se borre, ábrela desde la pantalla de inicio («Añadir a pantalla de inicio»).</p>
      <p class="aim-note">La primera vez también pide el PIN en esta dirección.</p>
      <div class="save-btns"><button class="btn ghost sm" id="mobHttpsOff">Quitar HTTPS</button></div>`
    : away.length ? `<p class="aim-note">Con Tailscale conectado en el móvil, entra desde cualquier sitio (con datos o en otra WiFi) con esta dirección:</p>
      ${addrs}
      <p class="aim-note">La primera vez también pide el PIN en esta dirección. El PC tiene que estar encendido, sin suspender y con la app abierta.</p>
      <div class="mob-https">
        <span class="mob-k">Con candado también fuera de casa</span>
        <p class="aim-note">Otra forma de tener candado es el HTTPS de Tailscale: vale también fuera de casa (solo dentro de tu red, nada queda abierto a internet) y evita que el Firewall de Windows la bloquee. Guarda lo que veas igual que el certificado de casa, pero por separado.</p>
        <p class="aim-note">La primera vez Tailscale te pide permitirlo en tu cuenta. Al activarlo, el nombre del PC y el de tu red de Tailscale quedan anotados en los registros públicos de certificados (no tu IP ni tus datos).</p>
        <div class="save-btns"><button class="btn sm" id="mobHttpsOn">Activar HTTPS</button></div>
        <div id="mobHttpsMsg"></div>
      </div>`
    : ts.installed ? `<p class="aim-note">Tailscale está instalado en este PC pero no está conectado. Ábrelo desde los iconos junto al reloj y entra con tu cuenta.</p>`
    : `<p class="aim-note">Para verla con datos o en otra WiFi hace falta Tailscale (gratis) en el PC y en el móvil. Crea una red privada y cifrada solo entre tus aparatos: no se abre nada a internet.</p>
      <ol class="mob-ol">
        <li><span class="mob-k">Instala Tailscale en este PC y entra con tu cuenta</span>
          <a class="btn ghost sm" href="https://tailscale.com/download/windows" target="_blank" rel="noopener">Descargar Tailscale</a></li>
        <li><span class="mob-k">Instala Tailscale en el móvil y entra con la misma cuenta</span>
          <p class="aim-note">Está en la App Store y en Google Play.</p></li>
        <li><span class="mob-k">Vuelve aquí</span>
          <p class="aim-note">Saldrá la dirección para entrar desde fuera de casa.</p></li>
      </ol>`;
  return `<div class="item mob-away"><b>Fuera de casa</b>${body}
      <div class="save-btns mob-ts-btns"><button class="btn ghost sm" id="mobTs">Comprobar otra vez</button></div></div>`;
}

// Configuración → Acerca de: versión, fuente oficial, licencia y avisos (ver LICENSE y AVISOS-DE-TERCEROS.md)
const OFFICIAL_REPO = "ferniplayer3d/cs2-stats";
function aboutPageHTML(upd) {
  const gh = p => `https://github.com/${OFFICIAL_REPO}${p}`;
  const repo = (upd && upd.repo) || "";
  return `<div class="item"><b>CS2 STATS ${esc((upd && upd.current) || "")}</b>
      <p>© 2026 FerniPlayer. Todos los derechos reservados.</p>
      <p><b>Versión oficial:</b> la única fuente oficial es <a href="${gh("")}" target="_blank" rel="noopener">github.com/${OFFICIAL_REPO}</a>. Cualquier copia publicada en otro sitio o por otra persona no es oficial.</p>
      ${repo && repo !== OFFICIAL_REPO ? `<p class="err">Esta copia busca las actualizaciones en <code>${esc(repo)}</code>, que no es la fuente oficial.</p>` : ""}
    </div>
    <div class="item"><b>Licencia</b>
      <p class="aim-note">Puedes usar CS2 STATS gratis para uso personal, pero no copiarla, modificarla, redistribuirla ni presentarla como tuya sin permiso del autor.</p>
      <div class="save-btns"><a class="btn sm" href="${gh("/blob/main/LICENSE")}" target="_blank" rel="noopener">Ver la licencia</a>
        <a class="btn ghost sm" href="${gh("/blob/main/AVISOS-DE-TERCEROS.md")}" target="_blank" rel="noopener">Licencias de terceros</a>
        <a class="btn ghost sm" href="${gh("/issues")}" target="_blank" rel="noopener">Feedback</a></div>
      <p class="aim-note">Incluye componentes de terceros con sus propias licencias: FFmpeg (GPL v3), Python y sus librerías, Tauri y los datos de cajas de CSGO-API (MIT).</p>
    </div>
    <div class="item"><b>Valve</b>
      <p class="aim-note">CS2 STATS es un proyecto no oficial y no tiene relación con Valve Corporation. Counter-Strike, Counter-Strike 2, CS2 y Steam son marcas de Valve Corporation.</p>
    </div>`;
}

async function openSettings() {
  const [s, ad, money, as, tilt, upd, lv, lg] = await Promise.all([api("/api/status?cuentas=1"), api("/api/autodemo"), api("/api/money"), api("/api/autostart"), api("/api/tilt"), api("/api/update"), api("/api/xp").catch(() => null),
    api("/api/achievements").then(r => r.summary).catch(() => null)]);
  const lk = await api("/api/leetify/key").catch(() => ({}));
  const st = ad.status, w = ad.webapi;
  const AD_ST = { ok: ["descargada", "up"], caducada: ["caducada en Valve", ""], error: ["error", "down"], pendiente: ["Valve aún la prepara", ""] };
  const errN = s.errors.length;
  if (!SET_PAGES.some(p => p.id === settingsPage)) settingsPage = SET_PAGES[0].id;
  const P = id => `<section class="set-pg" data-pg="${id}"${id === settingsPage ? "" : " hidden"}>
      <div class="set-h"><h3>${SET_PAGES.find(p => p.id === id).label}</h3></div><div class="settings-list">`, E = `</div></section>`;
  const prevScroll = $("#settingsBody .set-main")?.scrollTop || 0;
  $("#settingsBody").innerHTML = `
    <div class="set-wrap">
    <nav class="set-nav" aria-label="Secciones de la configuración">
      <div class="set-brand">Configuración</div>
      <div class="set-pill" aria-hidden="true"></div>
      ${SET_PAGES.map((p, i) => `${p.group !== (SET_PAGES[i - 1] || {}).group ? `${i ? `<div class="set-sep"></div>` : ""}${p.group ? `<div class="set-group">${p.group}</div>` : ""}` : ""}
        <button class="set-item${p.id === settingsPage ? " on" : ""}" data-pg="${p.id}">${setIcon(p.icon)}<span>${p.label}</span>${p.id === "carpetas" && errN ? `<em class="set-badge bad">${errN}</em>` : p.badge ? `<em class="set-badge">${p.badge}</em>` : ""}</button>`).join("")}
    </nav>
    <div class="set-main">
      <button class="close set-close" title="Cerrar (Esc)" aria-label="Cerrar" onclick="this.closest('dialog').close()">✕</button>
      ${P("apariencia")}${lookPageHTML()}${E}
      ${P("idioma")}
      <div class="item"><b>Idioma de la app · App language</b>
        <div class="seg" id="langSeg" translate="no">${Object.entries(I18N.langs).map(([k, l]) => `<button data-l="${k}"${I18N.lang === k ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
        <p class="aim-note">Cambia los textos de toda la app; la página se recarga al elegir. Los nombres de jugadores, mapas y skins no se traducen.</p>
      </div>${E}
      ${P("actualizaciones")}${updPageHTML(upd)}${E}
      ${P("acerca")}${aboutPageHTML(upd)}${E}
      ${P("movil")}<div id="mobPage"><div class="empty loading">Cargando…</div></div>${E}
      ${P("descanso")}
      <div class="item"><b>Aviso de descanso (tilt)</b>
        <label class="switch"><input type="checkbox" id="tiltOn" ${tilt.enabled ? "checked" : ""}> Avisarme con una notificación de Windows cuando lleve una mala racha</label>
        <div class="tilt-form${tilt.enabled ? "" : " off"}">
          <label>Tras <input type="number" id="tiltLosses" min="2" max="10" value="${tilt.losses}"${tilt.enabled ? "" : " disabled"}> derrotas seguidas</label>
          <label>o al perder <input type="number" id="tiltDrop" min="100" max="3000" step="50" value="${tilt.drop}"${tilt.enabled ? "" : " disabled"}> puntos de Premier en la sesión</label>
        </div>
        <p class="aim-note">También avisa si tu rating medio de las 3 últimas partidas baja de 0,80. Se comprueba al terminar cada partida (en vivo o al importar su demo), solo una vez por racha, y sale un aviso arriba en Estadísticas. Una sesión son partidas con menos de 100 minutos entre una y otra.</p>
        <div class="tilt-now">Ahora: ${tilt.session_matches ? `${tilt.session_matches} ${tilt.session_matches === 1 ? "partida" : "partidas"} en tu última sesión · racha de ${tilt.streak} ${tilt.streak === 1 ? "derrota" : "derrotas"}${tilt.premier_delta ? ` · Premier ${tilt.premier_delta > 0 ? "+" : ""}${tilt.premier_delta}` : ""}` : "sin partidas recientes"}</div>
      </div>${E}
      ${P("atajos")}
      <div class="item"><b>En cualquier parte</b>
        <div class="keys"><span><kbd>Ctrl</kbd> + <kbd>K</kbd></span>Buscar: secciones, partidas («mirage»), repeticiones («replay inferno»), ajustes y acciones</div>
        <div class="keys"><span><kbd>Esc</kbd></span>Cerrar la ventana abierta</div>
      </div>
      <div class="item"><b>En la Replay</b>
        <div class="keys"><span><kbd>Espacio</kbd></span>Reproducir / pausa</div>
        <div class="keys"><span><kbd>←</kbd> <kbd>→</kbd></span>5 segundos atrás / adelante (con <kbd>Mayús</kbd>, 1 segundo)</div>
        <div class="keys"><span><kbd>↑</kbd> <kbd>↓</kbd></span>Más o menos velocidad</div>
        <div class="keys"><span><kbd>N</kbd> <kbd>P</kbd></span>Ronda siguiente / anterior</div>
        <div class="keys"><span>Rueda · arrastrar · doble clic</span>Zoom · mover el mapa · ver todo</div>
      </div>
      <div class="item"><b>En la búsqueda</b>
        <div class="keys"><span><kbd>↑</kbd> <kbd>↓</kbd></span>Moverte por los resultados</div>
        <div class="keys"><span><kbd>Enter</kbd></span>Abrir el resultado marcado</div>
      </div>${E}
      ${P("inicio")}
      <div class="item"><b>Arrancar con CS2</b>
        <label class="switch"><input type="checkbox" id="asOn" ${as.enabled ? "checked" : ""}> Abrir CS2 STATS automáticamente al arrancar CS2</label>
        <div style="font-size:calc(12px * var(--fs));margin-top:4px;color:var(--muted)">${as.enabled ? (as.running ? "Vigilando: en cuanto abras CS2 se pone en marcha (en la bandeja de Windows, sin tapar el juego)." : "Activado: empezará a vigilar al iniciar Windows.") : "Desactivado: tendrás que abrirla tú (app de escritorio o iniciar.bat)."}</div>
        <div class="as-browser${as.enabled ? "" : " off"}" role="radiogroup" aria-label="Mostrar la app">
          <span>Mostrar la app</span>
          ${[["close", "Al cerrar CS2", "Ves tus estadísticas justo al terminar de jugar"], ["open", "Al abrir CS2", "Puede ponerse delante del juego un momento"], ["never", "Nunca", "La abres tú desde la bandeja o el menú Inicio"]]
            .map(([v, l, h]) => `<label title="${h}"><input type="radio" name="asBrowser" value="${v}"${as.browser === v ? " checked" : ""}${as.enabled ? "" : " disabled"}> ${l}</label>`).join("")}
        </div>
        <p class="aim-note">Un pequeño programa sin ventana se inicia con Windows y comprueba cada 5 segundos si CS2 está abierto. Así nunca se te olvida abrir la app y se registran tus partidas en vivo. Al cerrar CS2 la app sigue abierta para descargar la demo.</p>
      </div>${E}
      ${P("descarga")}
      <div class="item"><b>Descarga automática de demos</b>
        <label class="switch"><input type="checkbox" id="adOn" ${ad.enabled ? "checked" : ""}> Buscar y descargar mis demos nuevas cada 10 minutos</label>
        <div class="ad-tip">🎮 <b>Mientras juegas:</b> descarga la repetición en CS2 (Ver → Tus partidas → descargar) y la app la analiza en segundos. Con CS2 abierto la app no habla con Valve: Steam reserva esa conexión para el juego.</div>
        <div style="margin:6px 0">${st.running ? `<span class="heat-loading" style="margin:0">Buscando${st.downloading ? ` · descargando ${esc(st.downloading)}${st.progress != null ? " " + st.progress + "%" : ""}` : "…"}</span>` : esc(st.message || "Aún no ha buscado")}
          ${st.last_run ? `<span style="color:var(--muted);font-size:calc(12px * var(--fs))"> · última búsqueda ${date(st.last_run)}</span>` : ""}</div>
        <button class="btn primary" id="adRun">Buscar ahora</button>
        <p class="aim-note">Usa tu Steam abierto para preguntar a Valve por tus partidas recientes (como la pestaña «Tus partidas» de CS2) y baja las demos de sus servidores. No pide contraseña. Solo busca con CS2 cerrado, para no interferir con tus partidas.</p>
        ${ad.recent.length ? `<table style="margin-top:6px"><thead><tr><th>Partida</th><th>Estado</th><th>Vía</th></tr></thead><tbody>${ad.recent.map(r =>
          `<tr><td>${r.matchtime ? date(new Date(r.matchtime * 1000).toISOString()) : "—"}</td><td class="${(AD_ST[r.status] || [])[1] || ""}">${esc((AD_ST[r.status] || [r.status])[0])}${r.status === "error" ? ": " + esc(r.message) : ""}</td><td>${esc(r.source || "")}</td></tr>`).join("")}</tbody></table>` : ""}
      </div>${E}
      ${P("webapi")}
      <div class="item"><b>Steam Web API (opcional: no perder ninguna partida)</b>
        <p class="aim-note" style="margin-top:2px">Steam solo da tus últimas ~8 partidas. Con estos datos la app recorre todos tus códigos de partida nuevos. Se guardan solo en tu PC.</p>
        <div class="form-grid">
          <label>Clave de la Web API <a href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noopener">conseguirla</a>
            <input id="wKey" type="password" autocomplete="off" placeholder="${w.key ? esc(w.key) + " (guardada)" : "32 caracteres"}"></label>
          <label>Código de autenticación <a href="https://help.steampowered.com/es/wizard/HelpWithGameIssue/?appid=730&issueid=128" target="_blank" rel="noopener">conseguirlo</a>
            <input id="wAuth" type="password" autocomplete="off" placeholder="${w.auth ? "•••• (guardado)" : "XXXX-XXXXX-XXXX"}"></label>
          <label>Código de tu última partida
            <input id="wCode" autocomplete="off" placeholder="${w.last_code ? esc(w.last_code) : "CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx"}"></label>
        </div>
        <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn" id="wSave">Guardar</button>${w.key || w.auth ? `<button class="btn ghost" id="wClear">Borrar datos de la Web API</button>` : ""}</div>
        ${w.status ? `<div style="font-size:calc(12px * var(--fs));margin-top:6px;color:var(--muted)">Último uso: ${esc(w.status)}</div>` : ""}
      </div>${E}
      ${P("leetify")}
      <div class="item"><b>Clave de la API de Leetify</b>
        <p class="aim-note" style="margin-top:2px">Leetify ya no deja consultar perfiles sin clave. Con ella, la app mira el preaim, la reacción y la puntería de cada jugador (índice de sospecha) y sus mapas de las últimas partidas (veto). Es gratis: entra en leetify.com/app/developer con tu cuenta de Steam, crea una aplicación y copia su clave. Se guarda solo en tu PC.</p>
        <div class="form-grid">
          <label>Clave <a href="https://leetify.com/app/developer" target="_blank" rel="noopener">conseguirla</a>
            <input id="lkKey" type="password" autocomplete="off" spellcheck="false" placeholder="${lk.key ? esc(lk.key) + " (guardada)" : "Pega aquí la clave"}"></label>
        </div>
        <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn" id="lkSave">Comprobar y guardar</button>${lk.key ? `<button class="btn ghost" id="lkClear">Borrar la clave</button>` : ""}</div>
        ${lk.status ? `<div style="font-size:calc(12px * var(--fs));margin-top:6px;color:var(--muted)">Estado: ${esc(lk.status)}</div>` : ""}
      </div>${E}
      ${P("dinero")}
      <div class="item" id="moneyReset"><b>Contador de dinero en partida</b>
        <div class="mr-now">Ahora: ganado ${cash(money.earned)} · gastado ${cash(money.spent)} · total ${cash(money.total)}
          ${money.reset_at ? `<span class="mr-since">· contando desde el ${date(money.reset_at)}</span>` : ""}</div>
        <div class="mr-step" data-step="0"><button class="btn danger" id="mrStart">Reiniciar el dinero a 0</button>
          ${money.can_undo ? `<button class="btn ghost" id="mrUndo">Deshacer el último reinicio</button>` : ""}</div>
        <p class="aim-note">Pone GANADO, GASTADO y TOTAL a 0 y empieza a contar de nuevo. No borra ninguna partida.</p>
      </div>${E}
      ${P("niveles")}
      <div class="item" id="xpReset"><b>Progreso de los niveles</b>
        <div class="mr-now">${lv ? `Ahora: ${lv.prestige ? `prestigio ${lv.prestige} · ` : ""}nivel ${lv.level} · ${lv.total.toLocaleString(window.NUMLOC || "es-ES")} XP en ${lv.matches} ${lv.matches === 1 ? "partida" : "partidas"}` : "No se pudo leer tu nivel"}
          ${lv && lv.reset_at ? `<span class="mr-since">· contando desde el ${date(lv.reset_at)}</span>` : ""}</div>
        <div class="mr-step" data-step="0">${lv && lv.total ? `<button class="btn danger" id="xrStart">Reiniciar los niveles</button>` : ""}
          ${lv && lv.can_undo ? `<button class="btn ghost" id="xrUndo">Deshacer el último reinicio</button>` : ""}</div>
        <p class="aim-note">Vuelves al nivel 1 sin prestigio y solo cuentan las partidas que juegues a partir de ahora. No borra ninguna partida ni los logros. Se reinicia solo la cuenta elegida.</p>
      </div>${E}
      ${P("logros")}
      <div class="item" id="lgReset"><b>Logros conseguidos</b>
        <div class="mr-now">${lg ? `Ahora: ${lg.got} de ${lg.total} logros · ${lg.points.toLocaleString(window.NUMLOC || "es-ES")} puntos en ${lg.matches} ${lg.matches === 1 ? "partida" : "partidas"}` : "No se pudieron leer tus logros"}
          ${lg && lg.reset_at ? `<span class="mr-since">· contando desde el ${date(lg.reset_at)}</span>` : ""}</div>
        <div class="mr-step" data-step="0">${lg && lg.got ? `<button class="btn danger" id="lgStart">Reiniciar los logros</button>` : ""}
          ${lg && lg.can_undo ? `<button class="btn ghost" id="lgUndo">Deshacer el último reinicio</button>` : ""}</div>
        <p class="aim-note">Todos los logros vuelven a estar sin conseguir y solo cuentan las partidas que juegues a partir de ahora. No borra ninguna partida ni cambia tu nivel. Se reinicia solo la cuenta elegida.</p>
      </div>${E}
      ${P("obs")}
      <div class="item" id="obsPage"><b>Tus datos en directo, encima del juego</b>
        <p class="aim-note" style="margin-top:2px">Una página con fondo transparente que se actualiza cada segundo: marcador y ronda, K/D/A, ADR, vida y dinero, tu K/D, aim, rating y ADR de siempre, Premier, FACEIT, tu nivel y cómo vas hoy. El aim es de 0 a 100: la media de tus notas de Puntería, Mira, Rapidez y Cabeza en «Tu nivel» (qué parte de los jugadores de tus demos lo hace peor). Se ve en OBS, no en tu pantalla ni dentro del juego.</p>
        <div class="obs-opts">
          <label>Estilo <select id="obsStyle"><option value="barra">Barra (una línea)</option><option value="tarjeta">Tarjeta (en bloque)</option></select></label>
          <label>Tamaño <select id="obsScale"><option value="0.8">Pequeño</option><option value="1" selected>Normal</option><option value="1.3">Grande</option><option value="1.6">Muy grande</option></select></label>
          <label>Idioma <select id="obsLang"><option value="">Español</option><option value="en">English</option></select></label>
        </div>
        <div class="obs-opts obs-checks">
          ${[["kd", "K/D"], ["aim", "Aim (0–100)"], ["rating", "Rating"], ["adr", "ADR"], ["premier", "Premier"], ["faceit", "FACEIT"], ["nivel", "Nivel de la app"], ["hoy", "Partidas de hoy"], ["vida", "Vida y dinero"]].map(([k, l]) => `<label class="switch"><input type="checkbox" data-obs="${k}" checked> ${l}</label>`).join("")}
          <label class="switch"><input type="checkbox" id="obsAway"> Ocultarla cuando no estés en partida</label>
        </div>
        <div class="obs-url"><code id="obsUrl"></code><button class="btn sm" id="obsCopy">Copiar enlace</button></div>
        <div class="obs-prev"><iframe id="obsFrame" title="Vista previa para OBS"></iframe></div>
        <ol class="obs-steps">
          <li>En OBS, en «Fuentes», pulsa «+» y elige «Navegador».</li>
          <li>Pega el enlace en «URL», con ancho 1920 y alto 260. Si no cabe todo, la barra se encoge sola para no salirse.</li>
          <li>Colócala donde quieras en la escena. El fondo ya es transparente.</li>
        </ol>
        <p class="aim-note">Funciona con la app abierta en este PC. Usa solo los datos que ya manda CS2 a la app (GSI): no toca el juego.</p>
      </div>${E}
      ${P("juego")}
      <div class="item"><b>Carpeta de CS2</b><code>${esc(s.cs2_dir || "No encontrada")}</code>
        <p class="aim-note">${s.cs2_dir ? `Detectada automáticamente (${esc(s.cs2_how || "Steam")}). No se guarda: se busca en cada PC cada vez que arranca la app.` : "No la he encontrado: abre Steam una vez o comprueba que CS2 está instalado y pulsa «Buscar de nuevo»."}</p>
        <div style="margin-top:6px"><button class="btn sm" id="btnRedetect">Buscar de nuevo</button></div></div>
      <div class="item"><b>Game State Integration (estadísticas en vivo)</b>${s.gsi_installed ? "Instalado ✓ — si CS2 estaba abierto al instalarlo, reinícialo." : "No instalado"}
        <div style="margin-top:6px"><button class="btn" id="btnGsi">${s.gsi_installed ? "Reinstalar" : "Instalar"} GSI</button></div>
        <div style="color:var(--muted);font-size:calc(12px * var(--fs));margin-top:4px">Última señal del juego: ${s.gsi_last ? date(s.gsi_last) : "nunca"}</div></div>${E}
      ${P("cuenta")}
      <div class="item acc-intro"><b>Tus cuentas (detectadas en este PC)</b>
        <p class="aim-note">Cada cuenta va por separado: sus partidas y estadísticas no se mezclan con las de las demás. Pulsa una tarjeta para ver en la app los datos de esa cuenta (al entrar en CS2 con otra cuenta, la app cambia sola a esa).</p>
        <label class="switch"><input type="checkbox" id="accHeaderOn"${accHeaderOn() ? " checked" : ""}> Mostrar el selector de cuenta arriba, en la cabecera de la app</label></div>
      <div class="acc-cards" role="radiogroup" aria-label="Cuenta que ves en la app">
        ${Object.entries(s.accounts).map(([id, n]) => {
          const on = id === s.active_account, i = (s.account_info || {})[id] || {};
          return `<div class="acc-card${on ? " on" : ""}" role="radio" aria-checked="${on}" tabindex="0" data-acc-use="${id}">
            <div class="acc-card-h"><span class="acc-radio" aria-hidden="true"></span><span class="acc-name" translate="no">${esc(n)}</span>${on ? `<span class="tag">la que ves ahora</span>` : ""}</div>
            <code>${id}</code>
            <div class="acc-stats">
              <span><b>${(i.matches || 0).toLocaleString(window.NUMLOC || "es-ES")}</b> partidas</span>
              <span><b>${i.winrate != null ? fmt(i.winrate, 1) + "%" : "—"}</b> victorias</span>
              <span><b>${i.kd != null ? fmt(i.kd, 2) : "—"}</b> K/D</span>
              <span><b>${i.rating != null ? fmt(i.rating, 2) : "—"}</b> rating</span>
              ${i.premier ? `<span><b>${Number(i.premier).toLocaleString(window.NUMLOC || "es-ES")}</b> Premier</span>` : ""}
            </div>
            <small class="muted">${i.last ? "Última partida: " + date(i.last) : "Sin partidas todavía"}${i.csstats ? " · con perfil de csstats" : ""}</small>
            ${Object.keys(s.accounts).length > 1 ? `<div class="acc-card-f"><button class="btn ghost sm" data-acc-ex="${id}" data-acc-n="${esc(n)}">Quitar de la app</button></div>` : ""}
          </div>`; }).join("") || `<div class="item muted">No he encontrado ninguna cuenta de Steam en este PC.</div>`}
      </div>
      <div class="item"><b>Buscar más cuentas</b>
        <div class="acc-find"><button class="btn sm" id="accFindSet">Buscar más cuentas</button>
          <input id="accManual" placeholder="SteamID64 o enlace de tu perfil de Steam" aria-label="Añadir una cuenta a mano">
          <button class="btn ghost sm" id="accAddSet">Añadir</button></div>
        <p class="aim-note">Revisa todos los Steam del PC, también cuentas que Steam ya no recuerda; si no aparece, pega su enlace de perfil.</p></div>
      ${Object.keys(s.excluded || {}).length ? `<div class="item"><b>Quitadas de la app (sus partidas nuevas no se cuentan)</b>${Object.entries(s.excluded).map(([id, n]) => `<div class="acc-row muted"><span translate="no">${esc(n)}</span> <code>${id}</code> <button class="btn ghost sm" data-acc-in="${id}">Volver a añadir</button></div>`).join("")}
        <p class="aim-note">Si alguna no es tuya, quítala: se ignoran sus partidas nuevas en vivo y en las demos. Las que ya estaban importadas no se borran.</p></div>` : ""}
      ${E}
      ${P("guardado")}<div id="savesPage"><div class="item muted loading">Cargando…</div></div>${E}
      ${P("exportar")}<div id="exportPage"><div class="item muted loading">Cargando…</div></div>${E}
      ${P("clips")}<div id="clipsOptsPage"><div class="item muted loading">Cargando…</div></div>${E}
      ${P("discord")}<div id="discordPage"><div class="item muted loading">Cargando…</div></div>${E}
      ${P("carpetas")}
      <div class="item"><b>Carpetas donde busco demos (cada 10 minutos)</b>${s.demo_folders.map(f => `<code>${esc(f)}</code> <small class="muted">${f === s.upload_dir ? "carpeta de la app (demos importadas y descargadas)" : "de tu CS2, detectada automáticamente"}</small>`).join("<br>")}
        <p class="aim-note">Se buscan solas en cada PC a partir de la carpeta de CS2: no hace falta configurarlas.</p></div>
      ${s.errors.length ? `<div class="item"><b>Demos con error (${s.errors.length})</b>${s.errors.map(e => `<div class="err">${esc(e.path.split(/[\\/]/).pop())}: ${esc(e.message)}</div>`).join("")}
        <div style="margin-top:6px"><button class="btn" id="btnRetry">Reintentar</button></div></div>` : `<div class="item"><b>Demos con error</b>Ninguna ✓</div>`}
      ${E}
    </div></div>`;
  setupSettingsNav(prevScroll);
  renderSavesPage();
  renderExportPage();
  renderClipsOptsPage();
  if (window.Discord) Discord.renderPage();
  setupLookPage();
  $("#langSeg").onclick = e => { const b = e.target.closest("button"); if (!b || b.dataset.l === I18N.lang) return; $("#langSeg").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); I18N.set(b.dataset.l); };
  setupUpdPage();
  loadMobilePage();
  const tiltSave = async b => { const r = await fetch("/api/tilt", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then(x => x.json()); if (typeof loadTilt === "function") loadTilt(); return r; };
  $("#tiltOn").onchange = async e => { await tiltSave({ enabled: e.target.checked }); toast(e.target.checked ? "Aviso de descanso activado" : "Aviso de descanso desactivado"); openSettings(); };
  $("#tiltLosses").onchange = e => tiltSave({ losses: +e.target.value });
  $("#tiltDrop").onchange = e => tiltSave({ drop: +e.target.value });
  $("#btnRedetect").onclick = async () => { const r = await api("/api/status?redetect=1"); toast(r.cs2_dir ? "CS2 encontrado en " + r.cs2_dir : "No he encontrado CS2", 5000); openSettings(); };
  document.querySelectorAll("[data-acc-ex]").forEach(b => b.onclick = async () => {
    if (!confirm(`¿Quitar la cuenta ${b.dataset.accN} de la app? Sus partidas nuevas dejarán de contarse (las ya importadas no se borran). Puedes volver a añadirla aquí mismo.`)) return;
    const r = await post("/api/accounts/exclude", { id: b.dataset.accEx, exclude: true }); toast(r.ok ? "Cuenta quitada" : r.message, 4000); openSettings(); });
  const useAcc = async id => {
    if (id === accActive) return;
    const r = await post("/api/accounts/active", { id }); if (!r.ok) toast(r.message, 4000); await pollStatus(); openSettings(); };
  document.querySelectorAll("[data-acc-use]").forEach(c => {
    c.onclick = e => { if (!e.target.closest("button")) useAcc(c.dataset.accUse); };
    c.onkeydown = e => { if ((e.key === "Enter" || e.key === " ") && e.target === c) { e.preventDefault(); useAcc(c.dataset.accUse); } };
  });
  $("#accFindSet").onclick = () => searchAccounts();
  $("#accHeaderOn").onchange = e => {
    try { localStorage.setItem(ACC_HEADER, e.target.checked ? "1" : "0"); } catch { }
    accKey = null; pollStatus();
    toast(e.target.checked ? "Selector de cuenta visible arriba" : "Selector de cuenta oculto: cámbiala desde aquí", 3500);
  };
  const addManual = async () => { const v = $("#accManual").value.trim(); if (!v) { $("#accManual").focus(); return; } await searchAccounts(v); };
  $("#accAddSet").onclick = addManual;
  $("#accManual").onkeydown = e => { if (e.key === "Enter") addManual(); };
  document.querySelectorAll("[data-acc-in]").forEach(b => b.onclick = async () => {
    await post("/api/accounts/exclude", { id: b.dataset.accIn, exclude: false }); toast("Cuenta añadida de nuevo", 4000); openSettings(); });
  $("#btnGsi").onclick = async () => { const r = await api("/api/install-gsi", { method: "POST" }); toast(r.message, 6000); openSettings(); };
  const rt = $("#btnRetry"); if (rt) rt.onclick = async () => { await api("/api/retry", { method: "POST" }); toast("Reintentando…"); $("#settings").close(); };
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then(r => r.json());
  $("#adOn").onchange = e => post("/api/autodemo/settings", { enabled: e.target.checked }).then(() => openSettings());  document.querySelectorAll('input[name="asBrowser"]').forEach(r => r.onchange = async () => {
    const res = await post("/api/autostart", { browser: r.value }); toast(res.message, 4000);
  });
  $("#asOn").onchange = async e => {
    e.target.disabled = true;
    const r = await post("/api/autostart", { enabled: e.target.checked });
    toast(r.message, 5000); setTimeout(openSettings, 800);
  };
  $("#adRun").onclick = async () => {
    await post("/api/autodemo/run", {}); toast("Buscando tus demos en Steam…");
    const tick = setInterval(async () => { if (!$("#settings").open) return clearInterval(tick); const a = await api("/api/autodemo"); if (!a.status.running) clearInterval(tick); openSettings(); }, 2000);
  };
  $("#lkSave").onclick = async () => {
    const r = await post("/api/leetify/key", { key: $("#lkKey").value }).catch(() => ({ message: "No se pudo guardar" }));
    toast(r.message, 5000); if (r.ok) openSettings();
  };
  const lkc = $("#lkClear"); if (lkc) lkc.onclick = async () => { if (!confirm("¿Borrar la clave de Leetify?")) return; await post("/api/leetify/key", { clear: true }); openSettings(); };
  $("#wSave").onclick = async () => {
    const r = await post("/api/autodemo/settings", { key: $("#wKey").value, auth: $("#wAuth").value, last_code: $("#wCode").value });
    toast(r.message, 5000); if (r.ok) openSettings();
  };
  // Reinicio del dinero con doble comprobación (dos pasos antes de poner el contador a 0)
  const mr = $("#moneyReset .mr-step");
  const mrStep = n => {
    mr.dataset.step = n;
    if (n === 0) { openSettings(); return; }
    mr.innerHTML = n === 1
      ? `<div class="mr-ask">¿Estás seguro de que quieres reiniciar el dinero?</div>
         <button class="btn danger" id="mrYes1">Sí, reiniciar</button><button class="btn ghost" id="mrNo">Cancelar</button>`
      : `<div class="mr-ask strong">Última comprobación: el contador (${cash(money.earned)} ganados, ${cash(money.spent)} gastados) volverá a 0. ¿Seguro?</div>
         <button class="btn danger" id="mrYes2">Sí, poner a 0</button><button class="btn ghost" id="mrNo">No, dejarlo como está</button>`;
    $("#mrNo").onclick = () => mrStep(0);
    if (n === 1) { $("#mrYes1").onclick = () => mrStep(2); $("#mrNo").focus(); }
    else {
      $("#mrNo").focus();
      $("#mrYes2").onclick = async () => {
        const r = await post("/api/money/reset", { confirm: "REINICIAR" });
        toast(r.message, 5000); loadMoney(); openSettings();
      };
    }
  };
  $("#mrStart").onclick = () => mrStep(1);
  const mu = $("#mrUndo"); if (mu) mu.onclick = async () => { const r = await post("/api/money/reset", { undo: true }); toast(r.message, 5000); loadMoney(); openSettings(); };
  // Vista para OBS: el enlace se arma con las opciones elegidas (se recuerdan en este navegador)
  if ($("#obsPage")) {
    const K = "cs2fp.obs";
    let o = {}; try { o = JSON.parse(localStorage.getItem(K) || "{}"); } catch { }
    if (o.style) $("#obsStyle").value = o.style;
    if (o.scale) $("#obsScale").value = o.scale;
    if (o.lang != null) $("#obsLang").value = o.lang;
    (o.hide || []).forEach(k => { const c = $(`[data-obs="${k}"]`); if (c) c.checked = false; });
    $("#obsAway").checked = !!o.away;
    const url = () => {
      const hide = [...document.querySelectorAll("[data-obs]")].filter(c => !c.checked).map(c => c.dataset.obs);
      const q = new URLSearchParams();
      if ($("#obsStyle").value !== "barra") q.set("estilo", $("#obsStyle").value);
      if (hide.length) q.set("ocultar", hide.join(","));
      if ($("#obsAway").checked) q.set("fuera", "ocultar");
      if ($("#obsScale").value !== "1") q.set("escala", $("#obsScale").value);
      if ($("#obsLang").value) q.set("lang", $("#obsLang").value);
      localStorage.setItem(K, JSON.stringify({ style: $("#obsStyle").value, scale: $("#obsScale").value, lang: $("#obsLang").value, hide, away: $("#obsAway").checked }));
      const base = `http://localhost:${location.port || 80}/overlay`;
      return base + (q.toString() ? "?" + q : "");
    };
    const upd = () => { const u = url(); $("#obsUrl").textContent = u; $("#obsFrame").src = u.replace(/^http:\/\/localhost:\d+/, "").replace("fuera=ocultar", "") ; };
    $("#obsPage").querySelectorAll("select, input").forEach(i => i.onchange = upd);
    $("#obsCopy").onclick = () => navigator.clipboard.writeText($("#obsUrl").textContent).then(() => toast("Enlace copiado: pégalo en OBS → Fuente de navegador"), () => toast("No se pudo copiar: selecciónalo a mano"));
    upd();
  }
  // Reinicio de los niveles, con la misma doble comprobación que el dinero
  const xr = $("#xpReset .mr-step");
  const xpAfter = async r => { toast(r.message, 5000); try { const x = await api("/api/xp"); window.renderXp && renderXp(x, undefined); } catch { } openSettings(); };
  const xrStep = n => {
    if (n === 0) { openSettings(); return; }
    xr.innerHTML = n === 1
      ? `<div class="mr-ask">¿Estás seguro de que quieres reiniciar los niveles?</div>
         <button class="btn danger" id="xrYes1">Sí, reiniciar</button><button class="btn ghost" id="xrNo">Cancelar</button>`
      : `<div class="mr-ask strong">Última comprobación: pasarás del ${lv.prestige ? `prestigio ${lv.prestige}, nivel ${lv.level},` : `nivel ${lv.level}`} al nivel 1. ¿Seguro?</div>
         <button class="btn danger" id="xrYes2">Sí, volver al nivel 1</button><button class="btn ghost" id="xrNo">No, dejarlo como está</button>`;
    $("#xrNo").onclick = () => xrStep(0); $("#xrNo").focus();
    if (n === 1) $("#xrYes1").onclick = () => xrStep(2);
    else $("#xrYes2").onclick = async () => xpAfter(await post("/api/xp/reset", { confirm: "REINICIAR" }));
  };
  const xs = $("#xrStart"); if (xs) xs.onclick = () => lv && xrStep(1);
  const xu = $("#xrUndo"); if (xu) xu.onclick = async () => xpAfter(await post("/api/xp/reset", { undo: true }));
  // Reinicio de los logros, con la misma doble comprobación
  const lgBox = $("#lgReset .mr-step");
  const lgAfter = r => { toast(r.message, 5000); if (typeof setLogrosBadge === "function") setLogrosBadge(0); openSettings(); };
  const lgStep = n => {
    if (n === 0) { openSettings(); return; }
    lgBox.innerHTML = n === 1
      ? `<div class="mr-ask">¿Estás seguro de que quieres reiniciar los logros?</div>
         <button class="btn danger" id="lgYes1">Sí, reiniciar</button><button class="btn ghost" id="lgNo">Cancelar</button>`
      : `<div class="mr-ask strong">Última comprobación: tus ${lg.got} logros conseguidos volverán a estar sin conseguir. ¿Seguro?</div>
         <button class="btn danger" id="lgYes2">Sí, empezar de cero</button><button class="btn ghost" id="lgNo">No, dejarlos como están</button>`;
    $("#lgNo").onclick = () => lgStep(0); $("#lgNo").focus();
    if (n === 1) $("#lgYes1").onclick = () => lgStep(2);
    else $("#lgYes2").onclick = async () => lgAfter(await post("/api/logros/reset", { confirm: "REINICIAR" }));
  };
  const lgs = $("#lgStart"); if (lgs) lgs.onclick = () => lg && lgStep(1);
  const lgu = $("#lgUndo"); if (lgu) lgu.onclick = async () => lgAfter(await post("/api/logros/reset", { undo: true }));
  const wc = $("#wClear"); if (wc) wc.onclick = async () => { if (!confirm("¿Borrar la clave y los códigos de Steam guardados?")) return; await post("/api/autodemo/settings", { clear_webapi: true }); openSettings(); };
  // Al abrir, el foco va a la sección activa (si no, el navegador resalta «Mi cuenta» aunque estés en otra)
  if (!$("#settings").open) { $("#settings").showModal(); $("#settingsBody .set-item.on")?.focus({ preventScroll: true }); }
}

// ---------- Perfil de csstats.gg (foto de tus totales) ----------
async function loadCsProfile() {
  const p = await api("/api/csstats-profile"), el = $("#csProfile"), wrap = $("#csProfileWrap");
  if (!p || !p.summary) { wrap.hidden = true; return; }
  wrap.hidden = false;
  $("#csDate").textContent = "importado el " + date(p.imported_at);
  const s = p.summary;
  const tiles = [
    ["Partidas", s.Played, `${s.Won}${RL.W} · ${s.Lost}${RL.L} · ${s.Tied}${RL.T}`], ["% Victorias", s["Win Rate"], ""],
    ["Rating csstats", s["HLTV Rating"], ""], ["K/D", s["K/D"], `${s.Kills} / ${s.Deaths}`],
    ["ADR", s.ADR, ""], ["HS %", s["HS%"], `${s.Headshots} headshots`], ["KAST", s.KAST, ""],
    ["Rondas", s.Rounds, `${Number(s.Damage || 0).toLocaleString(window.NUMLOC || "es-ES")} de daño`],
  ];
  if (p.premier) tiles.unshift(["Premier " + (p.premier.season || "").replace("Season", "T."), Number(p.premier.current).toLocaleString(window.NUMLOC || "es-ES"), `máx. ${Number(p.premier.best).toLocaleString(window.NUMLOC || "es-ES")} · ${p.premier.wins} victorias`]);
  const clutch = Object.entries(p.clutch || {}).filter(([k]) => k !== "1vX");
  const ws = (p.weapons || []).slice(0, 15);
  el.innerHTML = `
    <div class="kpis">${tiles.map(([l, v, sub]) => `<div class="kpi"><div class="l">${esc(l)}</div><div class="v">${esc(v ?? "—")}</div><div class="s">${esc(sub)}</div></div>`).join("")}</div>
    <div class="grid2" style="margin-top:16px">
      <div>
        <h2>Clutches</h2>
        <table><thead><tr><th>Situación</th><th class="n">Éxito</th><th class="n">Ganados</th><th class="n">Perdidos</th></tr></thead><tbody>
        ${clutch.map(([k, c]) => `<tr><td>${k}</td><td class="n">${esc(c.pct)}</td><td class="n">${esc(c.w ?? "—")}</td><td class="n">${esc(c.l ?? "—")}</td></tr>`).join("")}
        </tbody></table>
        ${p.entry ? `<h2 style="margin-top:16px">Entradas (primer duelo)</h2><table><thead><tr><th></th><th class="n">Total</th><th class="n">T</th><th class="n">CT</th></tr></thead><tbody>
          <tr><td>% éxito</td>${p.entry.success.map(v => `<td class="n">${esc(v)}</td>`).join("")}</tr>
          <tr><td>% rondas en que entras</td>${p.entry.attempts.map(v => `<td class="n">${esc(v)}</td>`).join("")}</tr></tbody></table>` : ""}
      </div>
      <div class="table-wrap">
        <h2>Armas</h2>
        <table><thead><tr><th>Arma</th><th class="n">Kills</th><th class="n">HS%</th><th class="n">Precisión</th><th class="n">A la cabeza</th><th class="n">Daño</th></tr></thead><tbody>
        ${ws.map(w => `<tr><td>${esc(w.Weapon)}</td><td class="n">${esc(w.Kills)}</td><td class="n">${esc(w["HS%"])}</td><td class="n">${esc(w.Accuracy)}</td><td class="n">${esc(w.Head)}</td><td class="n">${Number(w.Damage || 0).toLocaleString(window.NUMLOC || "es-ES")}</td></tr>`).join("")}
        </tbody></table>
      </div>
    </div>
    ${p.maps?.length ? `<h2 style="margin-top:16px">Mapas según csstats</h2><div class="table-wrap"><table><thead><tr><th>Mapa</th><th class="n">Partidas</th><th class="n">% Vic.</th><th class="n">K/D</th><th class="n">ADR</th><th class="n">Rating</th><th class="n">KAST</th><th class="n">% Vic. T</th><th class="n">% Vic. CT</th></tr></thead><tbody>
      ${p.maps.map(m => `<tr><td>${esc(MAPS(m.Map))}</td><td class="n">${esc(m["Times Played"])}</td><td class="n">${esc(m["WR%"])}</td><td class="n">${esc(m["K/D"])}</td><td class="n">${esc(m.ADR)}</td><td class="n">${esc(m.Rating)}</td><td class="n">${esc(m.KAST)}</td><td class="n">${esc(m["T WR%"])}</td><td class="n">${esc(m["CT WR%"])}</td></tr>`).join("")}
      </tbody></table></div>` : ""}`;
}

function refresh() {
  loadSummary(); loadMatches(); loadCsProfile(); loadHeatAll(); loadInventory();
  if (typeof loadStatsNew === "function") loadStatsNew();   // previsión, vetos, compañeros, aviso de descanso
  // Extras y Análisis solo se calculan cuando están a la vista (o al entrar en la pestaña)
  if (location.hash === "#extras") loadExtras(); else extrasDirty = true;
  if (location.hash === "#analisis" && typeof loadAnalysis === "function") loadAnalysis(); else analysisDirty = true;
  if (location.hash === "#clips" && typeof loadClips === "function") loadClips(); else if (typeof clipsDirty !== "undefined") clipsDirty = true;
}
let extrasDirty = true, analysisDirty = true;
function loadExtras() { extrasDirty = false; if (window.Retos) { Retos.load(); Retos.loadMes(); } if (window.Wrapped) Wrapped.loadCard(); loadSessions(); loadDuels(); loadEconomy(); loadZones(); loadGoals(); loadAimTrend(); loadUtils(); }

// ---------- Zonas débiles por mapa ----------
let zoneState = { map: null, mode: "deaths", side: "", layer: "" }, zoneData = null;
const ZONE_MODES = { deaths: "Dónde mueres", killers: "Desde dónde te matan", kills: "Dónde matas" };
async function loadZones() {
  const box = $("#zones");
  try { zoneData = await api("/api/extras/zones?" + qs() + (zoneState.map ? "&zmap=" + encodeURIComponent(zoneState.map) : "")); }
  catch { box.innerHTML = `<div class="empty">No se pudieron calcular las zonas.</div>`; return; }
  if (!zoneData.map) { box.innerHTML = `<div class="empty">Necesitas demos analizadas con estos filtros.</div>`; $("#zonesTag").textContent = "tus demos"; return; }
  zoneState.map = zoneData.map;
  $("#zonesTag").textContent = `${zoneData.matches} ${zoneData.matches === 1 ? "demo" : "demos"} en ${MAPS(zoneData.map)}`;
  const layers = zoneData.layers || [""];
  if (!layers.includes(zoneState.layer)) zoneState.layer = "";
  box.innerHTML = `
    <div class="zone-bar">
      <label>Mapa <select id="zMap">${zoneData.maps.map(m => `<option value="${esc(m.map)}"${m.map === zoneData.map ? " selected" : ""}>${esc(MAPS(m.map))} (${m.n})</option>`).join("")}</select></label>
      <div class="seg" id="zMode">${Object.entries(ZONE_MODES).map(([k, l]) => `<button data-m="${k}"${k === zoneState.mode ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
      <div class="seg" id="zSide">${[["", "T y CT"], ["T", "T"], ["CT", "CT"]].map(([k, l]) => `<button data-s="${k}"${k === zoneState.side ? ' class="on"' : ""}>${l}</button>`).join("")}</div>
      <button class="btn sm ghost" id="zToMapas" title="Tus kills y muertes en cada callout del mapa">Ver por callouts</button>
      ${layers.length > 1 ? `<div class="seg" id="zLayer">${layers.map(l => `<button data-l="${l}"${l === zoneState.layer ? ' class="on"' : ""}>${l ? "Piso inferior" : "Piso superior"}</button>`).join("")}</div>` : ""}
    </div>
    <div class="zone-grid">
      <div class="zone-map"><canvas id="zCanvas" width="1024" height="1024" aria-label="Mapa de zonas"></canvas></div>
      <div class="zone-list" id="zList"></div>
    </div>`;
  $("#zMap").onchange = e => { zoneState.map = e.target.value; zoneState.layer = ""; loadZones(); };
  $("#zMode").onclick = e => { const b = e.target.closest("button"); if (b) { zoneState.mode = b.dataset.m; loadZonesDraw(); } };
  $("#zSide").onclick = e => { const b = e.target.closest("button"); if (b) { zoneState.side = b.dataset.s; loadZonesDraw(); } };
  $("#zToMapas").onclick = () => window.Mapas && Mapas.open({ map: zoneState.map, mode: "stats" });
  const zl = $("#zLayer"); if (zl) zl.onclick = e => { const b = e.target.closest("button"); if (b) { zoneState.layer = b.dataset.l; loadZonesDraw(); } };
  loadZonesDraw();
}
function loadZonesDraw() {
  const d = zoneData, st = zoneState;
  ["#zMode", "#zSide", "#zLayer"].forEach(s => $(s)?.querySelectorAll("button").forEach(b => b.classList.toggle("on",
    (b.dataset.m ?? b.dataset.s ?? b.dataset.l) === (s === "#zMode" ? st.mode : s === "#zSide" ? st.side : st.layer))));
  const pts = (d[st.mode] || []).filter(p => (!st.side || p.s === st.side) && (p.l || "") === st.layer);
  const c = $("#zCanvas"), g = c.getContext("2d");
  const img = new Image();
  img.onload = img.onerror = () => {
    g.clearRect(0, 0, 1024, 1024);
    if (img.naturalWidth) g.drawImage(img, 0, 0, 1024, 1024);
    g.fillStyle = "rgba(11,7,18,.5)"; g.fillRect(0, 0, 1024, 1024);
    if (st.mode === "killers") {  // líneas desde quien te mata hasta donde caes
      g.strokeStyle = "rgba(255,90,90,.28)"; g.lineWidth = 1.5;
      pts.forEach(p => { if (p.fx != null) { g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(p.fx, p.fy); g.stroke(); } });
    }
    heatLayer(g, pts, st.mode === "kills" ? [60, 220, 120] : [255, 70, 70]);
    const zs = d.zones.filter(z => (z.l || "") === st.layer && (!st.side || z.side === st.side));
    zs.forEach((z, i) => {
      const col = z.tag === "danger" ? "#ff4d5e" : z.tag === "strong" ? "#3ddc84" : "#f5c542";
      g.lineWidth = 3; g.strokeStyle = col; g.fillStyle = "rgba(11,7,18,.75)";
      g.beginPath(); g.arc(z.x, z.y, 17, 0, 7); g.fill(); g.stroke();
      g.fillStyle = col; g.font = "bold 17px system-ui"; g.textAlign = "center"; g.fillText(String(i + 1), z.x, z.y + 6);
    });
    $("#zList").innerHTML = `<div class="zone-sum"><b>${pts.length}</b> ${st.mode === "kills" ? "kills tuyas" : st.mode === "deaths" ? "muertes tuyas" : "rivales que te mataron"}${st.side ? " como " + st.side : ""}</div>` +
      (zs.length ? zs.map((z, i) => `<div class="zone-item ${z.tag}"><span class="zn">${i + 1}</span><div><b>${z.place_name ? `<span translate="no">${esc(z.place_name)}</span> · ` : ""}${z.tag === "danger" ? "Zona peligrosa" : z.tag === "strong" ? "Zona fuerte" : "Zona igualada"}</b>` +
        `<span>${z.kills} kills · ${z.deaths} muertes · K/D ${z.kd ?? "∞"}${z.side ? " · sobre todo como " + z.side : ""}</span></div></div>`).join("")
        : `<div class="empty">Aún no hay zonas con suficientes duelos aquí.</div>`) +
      `<p class="aim-note">Rojo: donde caes mucho y matas poco (cambia de posición o pide apoyo). Verde: donde ganas los duelos. Sale de tus ${d.matches} ${d.matches === 1 ? "demo" : "demos"} en ${esc(MAPS(d.map))}.</p>`;
  };
  img.src = `/api/radar/${d.map}${st.layer ? "?layer=" + st.layer : ""}`;
}
// Mancha de calor: se acumulan puntos difuminados y se colorean según la densidad
function heatLayer(g, pts, rgb) {
  if (!pts.length) return;
  const off = document.createElement("canvas"); off.width = off.height = 1024;
  const o = off.getContext("2d"), R = 34;
  pts.forEach(p => {
    const gr = o.createRadialGradient(p.x, p.y, 0, p.x, p.y, R);
    gr.addColorStop(0, "rgba(0,0,0,.35)"); gr.addColorStop(1, "rgba(0,0,0,0)");
    o.fillStyle = gr; o.beginPath(); o.arc(p.x, p.y, R, 0, 7); o.fill();
  });
  const im = o.getImageData(0, 0, 1024, 1024), a = im.data;
  for (let i = 3; i < a.length; i += 4) {
    const v = a[i]; if (!v) continue;
    const t = Math.min(1, v / 200);
    a[i - 3] = rgb[0] + (255 - rgb[0]) * t * t; a[i - 2] = rgb[1] + (235 - rgb[1]) * t * t; a[i - 1] = rgb[2] * (1 - t) + 80 * t * t;
    a[i] = Math.min(230, 60 + v * 1.6);
  }
  o.putImageData(im, 0, 0);
  g.drawImage(off, 0, 0);
}

// ---------- Objetivos ----------
let goalsData = null;
async function loadGoals() {
  try { goalsData = await api("/api/goals"); } catch { $("#goals").innerHTML = `<div class="empty">No se pudieron cargar los objetivos.</div>`; return; }
  renderGoals();
}
function goalVal(v, m) { return v == null ? "—" : fmt(v, m.dec) + (m.pct ? "%" : ""); }
function renderGoals() {
  const d = goalsData, M = d.metrics;
  const first = Object.keys(M)[0];
  const sug = k => { const v = d.now[k]; if (v == null) return ""; const f = M[k].higher ? 1.05 : 0.92; return (v * f).toFixed(M[k].dec); };
  $("#goals").innerHTML = `
    <div class="goal-list">${d.goals.length ? d.goals.map((g, i) => {
      const up = g.previous != null && g.current != null ? (g.current - g.previous) * (g.higher ? 1 : -1) : null;
      return `<div class="goal ${g.done ? "done" : ""}">
        <div class="goal-h"><b>${esc(g.label)} ${g.higher ? "≥" : "≤"} ${goalVal(g.target, g)}</b><span class="muted">últimas ${g.last} partidas</span>
          <button class="goal-x" data-i="${i}" title="Quitar objetivo" aria-label="Quitar objetivo">✕</button></div>
        <div class="goal-bar"><i style="width:${g.progress}%"></i></div>
        <div class="goal-s"><span class="goal-now">${goalVal(g.current, g)}</span>${g.done ? '<span class="up">✓ conseguido</span>' : `<span class="muted">${g.progress.toFixed(0)}% del objetivo</span>`}
          ${up == null ? "" : `<span class="${up >= 0 ? "up" : "down"}">${up >= 0 ? "▲" : "▼"} ${goalVal(Math.abs(g.current - g.previous), g)} vs las ${g.last} anteriores</span>`}
          <span class="muted">· media histórica ${goalVal(g.overall, g)}</span></div>
      </div>`;
    }).join("") : `<div class="empty">Aún no tienes objetivos. Crea uno abajo (te propongo una mejora del 5% sobre tus últimas 10 partidas).</div>`}</div>
    <div class="goal-form">
      <label>Métrica <select id="gMetric">${Object.entries(M).map(([k, m]) => `<option value="${k}">${esc(m.label)}</option>`).join("")}</select></label>
      <label>Objetivo <input id="gTarget" type="number" step="any" inputmode="decimal" value="${sug(first)}"></label>
      <label>En las últimas <select id="gLast"><option>10</option><option>20</option><option>50</option></select> partidas</label>
      <button class="btn primary" id="gAdd">Añadir objetivo</button>
      <span class="muted" id="gNow">ahora: ${goalVal(d.now[first], M[first])}</span>
    </div>`;
  $("#gMetric").onchange = e => { $("#gTarget").value = sug(e.target.value); $("#gNow").textContent = "ahora: " + goalVal(d.now[e.target.value], M[e.target.value]); };
  const save = list => fetch("/api/goals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ goals: list }) }).then(r => r.json()).then(r => { goalsData = r; renderGoals(); });
  const cur = () => d.goals.map(g => ({ metric: g.metric, target: g.target, last: g.last }));
  $("#gAdd").onclick = () => {
    const t = parseFloat(String($("#gTarget").value).replace(",", "."));
    if (!isFinite(t)) { toast("Escribe un número para el objetivo"); return; }
    save([...cur(), { metric: $("#gMetric").value, target: t, last: +$("#gLast").value }]);
  };
  $("#goals").querySelectorAll(".goal-x").forEach(b => b.onclick = () => save(cur().filter((_, i) => i !== +b.dataset.i)));
}

// ---------- Tendencia de puntería ----------
async function loadAimTrend() {
  let rows;
  try { rows = await api("/api/extras/aim?" + qs()); } catch { return; }
  const box = $("#aimTrend");
  if (rows.length < 2) { box.innerHTML = `<div class="empty">Necesitas al menos 2 demos analizadas con estos filtros.</div>`; return; }
  const defs = [["sacc", "Precisión a la vista", "%", true, "de tus balas con un rival a la vista"], ["first_acc", "Primera bala", "%", true, "aciertos con el primer disparo"],
    ["hs", "Impactos a la cabeza", "%", true, "de tus impactos"], ["xhair", "Colocación de mira", "°", false, "grados hasta el rival al aparecer"],
    ["ttd", "Tiempo hasta el daño", " ms", false, "desde que aparece el rival"], ["still", "Disparas quieto", "%", true, "balas de rifle con un rival a la vista"],
    ["spray", "Control de ráfaga", "%", true, "aciertos desde la 4.ª bala"], ["ttk", "Tiempo para matar", " ms", false, "desde el primer impacto"]];
  box.innerHTML = `<div class="trend-grid">${defs.map(([k, l, u, higher, sub]) => {
    const v = rows.map(r => r[k]).filter(x => x != null);
    if (v.length < 2) return "";
    const avg = v.reduce((a, b) => a + b, 0) / v.length, half = Math.floor(v.length / 2);
    const a1 = v.slice(0, half).reduce((a, b) => a + b, 0) / half, a2 = v.slice(half).reduce((a, b) => a + b, 0) / (v.length - half);
    const better = higher ? a2 > a1 : a2 < a1, delta = a2 - a1;
    return `<div class="trend"><div class="l">${l}</div><div class="trend-v">${fmt(v[v.length - 1], u === " ms" ? 0 : 1)}${u}
      <small class="${Math.abs(delta) < 0.05 ? "muted" : better ? "up" : "down"}">${delta >= 0 ? "▲" : "▼"} ${fmt(Math.abs(delta), u === " ms" ? 0 : 1)}${u}</small></div>
      ${sparkline(rows.filter(r => r[k] != null), k, higher)}<div class="s">media ${fmt(avg, u === " ms" ? 0 : 1)}${u} · ${sub}</div></div>`;
  }).join("")}</div><p class="aim-note">La flecha compara tus partidas más recientes con las primeras: verde si mejoras (en mira y tiempo para matar, menos es mejor).</p>`;
}
function sparkline(rows, k, higher) {
  const W = 220, H = 46, v = rows.map(r => r[k]), lo = Math.min(...v), hi = Math.max(...v), sp = hi - lo || 1;
  const x = i => 4 + i * (W - 8) / (v.length - 1), y = val => H - 5 - (val - lo) / sp * (H - 10);
  const pts = v.map((val, i) => `${x(i).toFixed(1)},${y(val).toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Evolución">
    <polyline points="${pts}" fill="none" stroke="var(--neon)" stroke-width="2" stroke-linejoin="round"/>
    ${rows.map((r, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(v[i]).toFixed(1)}" r="3" fill="var(--neon)"><title>${MAPS(r.map)} · ${date(r.played_at)}: ${v[i]}</title></circle>`).join("")}</svg>`;
}

// ---------- Utilidades: avisos, copias de seguridad y alertas de precio ----------
async function loadUtils() {
  let u;
  try { u = await api("/api/utils"); } catch { $("#utils").innerHTML = `<div class="empty">No se pudo cargar.</div>`; return; }
  const kb = n => n > 1048576 ? dec(n / 1048576, 1) + " MB" : Math.round(n / 1024) + " KB";
  const euro = v => v == null ? "—" : v.toFixed(2).replace(".", DSEP()).replace(/\B(?=(\d{3})+(?!\d))/g, THS()) + " €";
  const post = (url, b) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());
  $("#utils").innerHTML = `
    <div class="util-grid">
      <div class="util"><h3 class="sess-h">Avisos de Windows</h3>
        <label class="switch"><input type="checkbox" id="uNotify"${u.notify ? " checked" : ""}> Avisarme cuando una partida esté procesada y cuando salte una alerta de precio</label>
        <div style="margin-top:8px"><button class="btn" id="uTest">Probar aviso</button></div>
        <p class="aim-note">Sale en la esquina de Windows aunque no tengas la ventana abierta (la app tiene que estar funcionando: en la bandeja o con iniciar.bat).</p>
      </div>
      <div class="util"><h3 class="sess-h">Copias de seguridad <small>${u.last_backup ? "última: " + date(u.last_backup) : "ninguna todavía"}</small></h3>
        <div class="bk-dir">${u.backup_dir ? `Carpeta: <code>${esc(u.backup_dir)}</code> <button class="btn ghost sm" id="uBackupDir">Cambiar…</button>` : `<span class="muted">Aún no has elegido carpeta: sin ella no se hacen copias automáticas.</span> <button class="btn sm" id="uBackupDir">Elegir carpeta…</button>`}</div>
        <button class="btn primary" id="uBackup">Hacer copia ahora</button>
        <div class="backup-list">${u.backups.length ? u.backups.map(b => `<div class="bk"><span>${date(b.at)}${b.auto ? ' <small class="muted">auto</small>' : ""}</span><span class="muted">${kb(b.size)}</span><a href="/api/utils/backup/${encodeURIComponent(b.name)}" download>Descargar</a></div>`).join("") : `<div class="muted">Aún no hay copias.</div>`}</div>
        <p class="aim-note">Con carpeta elegida se hace una copia automática cada semana y se guardan las 10 últimas. Para restaurar una, cierra la app y cámbiala por <code>${esc(u.db_path)}</code>.</p>
      </div>
    </div>
    <div class="util"><h3 class="sess-h">Alertas de precio <small>se revisan cada hora con los precios de CSFloat</small></h3>
      ${u.items.length ? `<div class="alert-form">
        <label>Skin <select id="aItem">${u.items.map(i => `<option value="${esc(i.name)}" data-p="${i.unit_eur}">${esc(i.name)} · ${euro(i.unit_eur)}</option>`).join("")}</select></label>
        <label>Avisar si <select id="aCond"><option value="above">sube por encima de</option><option value="below">baja de</option></select></label>
        <label>Precio <input id="aPrice" type="number" min="0" step="0.01" inputmode="decimal"> €</label>
        <button class="btn primary" id="aAdd">Crear alerta</button>
      </div>` : `<div class="empty">Necesitas tu inventario cargado (sección Inventario de Steam) para elegir skins.</div>`}
      <div class="table-wrap"><table class="alert-t"><thead><tr><th>Skin</th><th>Condición</th><th class="n">Precio ahora</th><th>Estado</th><th></th></tr></thead><tbody>
        ${u.alerts.length ? u.alerts.map(a => `<tr><td>${esc(a.item)}</td><td>${a.cond === "above" ? "sube de" : "baja de"} ${euro(a.price_eur)}</td><td class="n">${euro(a.last_price)}</td>` +
          `<td>${a.active ? `<span class="muted">vigilando${a.checked_at ? " · " + date(a.checked_at) : ""}</span>` : `<span class="up">✓ cumplida ${a.triggered_at ? date(a.triggered_at) : ""}</span>`}</td>` +
          `<td><button class="btn ghost danger aDel" data-id="${a.id}" title="Borrar alerta">✕</button></td></tr>`).join("") : `<tr><td colspan="5" class="muted">Sin alertas.</td></tr>`}
      </tbody></table></div>
      ${u.alerts.some(a => a.active) ? `<button class="btn" id="aCheck" style="margin-top:8px">Revisar precios ahora</button>` : ""}
    </div>`;
  $("#uNotify").onchange = e => post("/api/utils/notify", { enabled: e.target.checked });
  $("#uTest").onclick = async () => { const r = await post("/api/utils/notify", { test: true }); toast(r.message, 4000); };
  $("#uBackup").onclick = async () => {
    $("#uBackup").disabled = true;
    if (!u.backup_dir) toast("Elige en la ventana de Windows la carpeta de las copias…", 60000);
    const r = await post("/api/utils/backup"); toast(r.message, 5000); loadUtils(); };
  $("#uBackupDir").onclick = async () => {
    $("#uBackupDir").disabled = true; toast("Elige la carpeta en la ventana de Windows…", 60000);
    const r = await post("/api/saves/folder/choose", { kind: "backups" }); toast(r.ok ? "Las copias se guardarán en " + r.dir : "No se ha cambiado la carpeta", 5000); loadUtils(); };
  const it = $("#aItem");
  if (it) {
    const fill = () => { const p = +it.selectedOptions[0].dataset.p; $("#aPrice").value = (p * ($("#aCond").value === "above" ? 1.1 : 0.9)).toFixed(2); };
    it.onchange = fill; $("#aCond").onchange = fill; fill();
    $("#aAdd").onclick = async () => {
      const r = await post("/api/utils/alerts", { item: it.value, cond: $("#aCond").value, price: parseFloat(String($("#aPrice").value).replace(",", ".")) });
      toast(r.message, 4000); if (r.ok) loadUtils();
    };
  }
  $("#utils").querySelectorAll(".aDel").forEach(b => b.onclick = async () => { await fetch("/api/utils/alerts/" + b.dataset.id, { method: "DELETE" }); loadUtils(); });
  const ck = $("#aCheck"); if (ck) ck.onclick = async () => { ck.disabled = true; const r = await post("/api/utils/alerts/check"); toast(r.message, 5000); loadUtils(); };
}

// ---------- Duelos, tradeos y clutches ----------
const rateCls = (v, ref = 50) => v == null || Math.abs(v - ref) < 1 ? "" : v > ref ? "up" : "down";
// Barra partida en dos: ganados (verde) frente a perdidos (rojo)
const wlBar = (w, l) => { const n = w + l; return n ? `<div class="wl"><i class="w" style="width:${(100 * w / n).toFixed(1)}%"></i><i class="l" style="width:${(100 * l / n).toFixed(1)}%"></i></div>` : `<div class="wl"></div>`; };
async function loadDuels() {
  const box = $("#duels");
  let d;
  try { d = await api("/api/extras/duels?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudieron analizar los duelos.</div>`; return; }
  $("#duelsTag").textContent = `${d.matches} ${d.matches === 1 ? "demo" : "demos"} · ${d.rounds} rondas`;
  if (!d.matches) { box.innerHTML = `<div class="empty">Necesitas demos analizadas con estos filtros (se bajan solas tras cada partida).</div>`; return; }
  const o = d.opening, t = d.trades, ct = d.clutch_total;
  const opTile = (lbl, x) => `<div class="kpi"><div class="l">${lbl}</div><div class="v ${rateCls(x.rate)}">${pctTxt(x.rate)}</div>` +
    `${wlBar(x.won, x.lost)}<div class="s">${x.won} ganados · ${x.lost} perdidos</div></div>`;
  const row = (name, x) => `<tr><td>${name}</td><td class="n">${x.n}</td><td class="wlc">${wlBar(x.won ?? x.kills, x.lost ?? x.deaths)}</td><td class="n ${rateCls(x.rate)}">${pctTxt(x.rate)}</td></tr>`;
  box.innerHTML = `
    <h3 class="sess-h">Duelos iniciales <small>la primera baja de la ronda, cuando participas tú</small></h3>
    <div class="kpis sess-kpis">${opTile("Total", o.all)}${opTile("Como T", o.T)}${opTile("Como CT", o.CT)}
      <div class="kpi"><div class="l">Entras en</div><div class="v">${pctTxt(d.rounds ? 100 * o.all.n / d.rounds : null)}</div><div class="s">de las rondas abres tú el duelo</div></div></div>
    <div class="grid2 sess-grid">
      <div><h3 class="sess-h">Por mapa</h3><table class="duel-t"><thead><tr><th>Mapa</th><th class="n">Duelos</th><th></th><th class="n">Ganados</th></tr></thead><tbody>
        ${d.opening_maps.map(x => row(esc(MAPS(x.map)), x)).join("")}</tbody></table></div>
      <div><h3 class="sess-h">Por arma</h3><table class="duel-t"><thead><tr><th>Arma</th><th class="n">Duelos</th><th></th><th class="n">Ganados</th></tr></thead><tbody>
        ${d.opening_weapons.map(x => row(`<span class="wi-item">${wIcon(x.weapon)}<span class="wn">${esc(weaponName(x.weapon))}</span></span>`, x)).join("")}</tbody></table></div>
    </div>

    <h3 class="sess-h">Duelos por distancia <small>todas tus kills y muertes · ganados = tus kills</small></h3>
    <div class="kpis dist-kpis">${d.distance.map(x => `<div class="kpi"><div class="l">${x.label} <span>${x.range}</span></div>` +
      `<div class="v ${rateCls(x.rate)}">${pctTxt(x.rate)}</div>${wlBar(x.kills, x.deaths)}<div class="s">${x.kills} kills · ${x.deaths} muertes</div></div>`).join("")}</div>

    <div class="grid2 sess-grid">
      <div><h3 class="sess-h">Tradeos <small>vengar a un compañero en menos de 5 s</small></h3>
        <div class="kpis sess-after">
          <div class="kpi"><div class="l">Tus muertes tradeadas</div><div class="v ${rateCls(t.traded_rate, 25)}">${pctTxt(t.traded_rate)}</div><div class="s">${t.traded} de ${t.my_deaths} · ${t.untraded} sin vengar</div></div>
          <div class="kpi"><div class="l">Tradeos que haces tú</div><div class="v">${t.trade_kills}</div><div class="s">${pctTxt(t.i_traded_rate)} de las muertes de tus compañeros</div></div>
        </div>
        <p class="aim-note">${t.traded_rate != null && t.traded_rate < 20 ? "Mueres muchas veces sin que nadie te vengue: juega más cerca de tus compañeros o espera a que te sigan antes de asomarte." : "Tu equipo suele estar cerca para vengarte cuando caes."}</p>
      </div>
      <div><h3 class="sess-h">Clutches <small>te quedas solo contra X rivales · ${ct.won} de ${ct.n} ganados</small></h3>
        <table class="duel-t"><thead><tr><th>Situación</th><th class="n">Veces</th><th></th><th class="n">Ganados</th></tr></thead><tbody>
          ${d.clutch.map(x => row(`1 contra ${x.vs}`, x)).join("")}</tbody></table>
        ${d.clutch_recent.length ? `<div class="clutch-recent">${d.clutch_recent.map(c => `<button class="chip ${c.won ? "ok" : "ko"}" data-id="${c.match_id}" title="Abrir la partida">1v${c.vs} · ${esc(MAPS(c.map))} R${c.round} ${c.won ? "✓" : "✗"}</button>`).join("")}</div>` : ""}
      </div>
    </div>
    <p class="aim-note">Sale de las ${d.matches} partidas con demo analizada que cumplen los filtros: cuantas más demos, más fiable.</p>`;
  box.querySelectorAll(".clutch-recent [data-id]").forEach(b => b.onclick = () => openMatch(+b.dataset.id));
}

// ---------- Economía por ronda ----------
async function loadEconomy() {
  const box = $("#economy");
  let e;
  try { e = await api("/api/extras/economy?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudo analizar la economía.</div>`; return; }
  $("#econTag").textContent = e.rounds ? `${e.matches} demos · ${e.rounds} rondas` : "tus demos";
  if (!e.rounds) { box.innerHTML = `<div class="empty">Necesitas demos analizadas con estos filtros.</div>`; return; }
  const L = e.labels, cell = x => x.n ? `<td class="n ${rateCls(x.rate)}" title="${x.won} de ${x.n} rondas">${pctTxt(x.rate)}<small>${x.n}</small></td>` : `<td class="n muted">—</td>`;
  const types = ["eco", "force", "full"];
  // Las ecos se juegan para perder (ahorrar): el punto débil se busca entre pistolas, force y compra completa
  const worst = e.by_type.filter(x => x.n >= 5 && x.type !== "eco").sort((a, b) => a.rate - b.rate)[0];
  const sideCell = x => x.n ? `<span class="${rateCls(x.rate)}">${pctTxt(x.rate)}</span> <small class="muted">${x.n}</small>` : "—";
  box.innerHTML = `
    <h3 class="sess-h">Según la compra de tu equipo <small>valor medio del equipo al acabar la compra: eco &lt; $1.500 · force $1.500–3.500 · completa ≥ $3.500</small></h3>
    <div class="table-wrap"><table><thead><tr><th>Compra</th><th class="n">Rondas</th><th></th><th class="n">Ganadas</th><th class="n">Como T</th><th class="n">Como CT</th><th class="n">Tus kills/ronda</th><th class="n">Tu ADR</th><th class="n">Sobrevives</th></tr></thead><tbody>
      ${e.by_type.map(x => `<tr><td><b>${x.label}</b></td><td class="n">${x.n}</td><td class="wlc">${wlBar(x.won, x.n - x.won)}</td><td class="n ${rateCls(x.rate)}">${pctTxt(x.rate)}</td>` +
        `<td class="n">${sideCell(x.T)}</td><td class="n">${sideCell(x.CT)}</td><td class="n">${x.kpr ?? "—"}</td><td class="n">${x.adr ?? "—"}</td><td class="n">${pctTxt(x.survive)}</td></tr>`).join("")}
    </tbody></table></div>
    ${worst ? `<div class="sess-advice ${worst.rate < 40 ? "warn" : "good"}">${worst.rate < 40
      ? `Tu punto débil: ${worst.label.toLowerCase()}. Ganas solo el ${pctTxt(worst.rate)} de esas rondas${worst.CT.n && worst.T.n ? ` (${pctTxt(worst.T.rate)} como T, ${pctTxt(worst.CT.rate)} como CT)` : ""}.`
      : `No hay un tipo de compra en el que te hundas: tu peor caso, ${worst.label.toLowerCase()}, aún gana el ${pctTxt(worst.rate)}.`}</div>` : ""}

    <div class="grid2 sess-grid">
      <div><h3 class="sess-h">Tu compra contra la del rival <small>% de rondas ganadas · debajo: rondas</small></h3>
        <table class="econ-m"><thead><tr><th>Tú \\ Rival</th>${types.map(b => `<th class="n">${L[b]}</th>`).join("")}</tr></thead><tbody>
          ${types.map(a => `<tr><th>${L[a]}</th>${types.map(b => cell(e.matrix.find(m => m.mine === a && m.theirs === b))).join("")}</tr>`).join("")}
        </tbody></table></div>
      <div><h3 class="sess-h">Momentos clave</h3>
        <div class="kpis sess-after">
          <div class="kpi"><div class="l">Pistolas ganadas</div><div class="v ${rateCls(e.by_type[0].rate)}">${pctTxt(e.by_type[0].rate)}</div><div class="s">${e.by_type[0].won} de ${e.by_type[0].n}</div></div>
          <div class="kpi"><div class="l">2.ª ronda tras ganar pistolas</div><div class="v ${rateCls(e.after_pistol_win.rate, 70)}">${pctTxt(e.after_pistol_win.rate)}</div><div class="s">${e.after_pistol_win.won} de ${e.after_pistol_win.n} convertidas</div></div>
          <div class="kpi"><div class="l">Antieco (completa vs eco)</div><div class="v ${rateCls(e.anti_eco.rate, 85)}">${pctTxt(e.anti_eco.rate)}</div><div class="s">${e.anti_eco.n - e.anti_eco.won} rondas regaladas de ${e.anti_eco.n}</div></div>
          <div class="kpi"><div class="l">Rondas robadas</div><div class="v ${rateCls(e.upset.rate, 30)}">${pctTxt(e.upset.rate)}</div><div class="s">eco/force contra compra completa · ${e.upset.won} de ${e.upset.n}</div></div>
        </div>
        <p class="aim-note">Tu equipo medio vale $${String(e.avg_equip.T).replace(/\B(?=(\d{3})+(?!\d))/g, THS())} como T y $${String(e.avg_equip.CT).replace(/\B(?=(\d{3})+(?!\d))/g, THS())} como CT.
          ${e.desync.n ? `${e.desync.n} ${e.desync.n === 1 ? "vez" : "veces"} no compraste mientras tu equipo hacía compra completa (ganasteis ${e.desync.won}).` : "Siempre compras a la vez que tu equipo."}</p>
      </div>
    </div>`;
}

// ---------- Sesiones: cansancio, horas, días y rachas ----------
const pctTxt = v => v == null ? "—" : fmt(v, 0) + "%";
// Columnas que suben (verde) o bajan (rojo) respecto a tu winrate medio; atenuadas si hay pocas partidas
function divBars(items, avg, min, compact = false, labelKey = "label") {
  const max = Math.max(8, ...items.filter(i => i.n).map(i => Math.abs(i.winrate - avg)));
  return `<div class="dbars">` + items.map(i => {
    if (!i.n) return `<div class="dcol empty" title="Sin partidas"><div class="dv">—</div><div class="dplot"></div><div class="dl">${esc(i[labelKey])}</div><div class="dn">0</div></div>`;
    const d = i.winrate - avg, h = Math.min(50, 50 * Math.abs(d) / max);
    const tone = Math.abs(d) < 1 ? "flat" : d > 0 ? "pos" : "neg";  // menos de 1 punto: igual que tu media
    return `<div class="dcol${i.n < min ? " few" : ""}" title="${esc(i[labelKey])}: ${pctTxt(i.winrate)} de victorias (${i.w}V · ${i.l}D) · rating ${i.rating ?? "—"} · K/D ${i.kd ?? "—"} · ${i.n} partidas${i.n < min ? " (pocas: dato poco fiable)" : ""}">` +
      `<div class="dv ${tone === "flat" ? "" : tone === "pos" ? "up" : "down"}">${pctTxt(i.winrate)}</div>` +
      `<div class="dplot"><div class="dbar ${tone}" style="height:${tone === "flat" ? 0 : h.toFixed(1)}%"></div></div>` +
      `<div class="dl">${esc(i[labelKey])}</div><div class="dn">${compact ? i.n : `${i.n} · ${i.rating ?? "—"}`}</div></div>`;
  }).join("") + `</div>`;
}
async function loadSessions() {
  const box = $("#sessions");
  let d;
  try { d = await api("/api/sessions?" + qs()); } catch { box.innerHTML = `<div class="empty">No se pudieron calcular las sesiones.</div>`; return; }
  if (!d.n) { box.innerHTML = `<div class="empty">Sin partidas con estos filtros.</div>`; return; }
  const s = d.summary, min = d.min_reliable, all = d.by_pos.reduce((a, p) => a + p.w, 0) / d.n * 100;
  const sk = d.streaks, A = d.after;
  const fd = t => new Date(t).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "2-digit" });
  const streak = (lbl, x, cls) => `<div class="kpi"><div class="l">${lbl}</div><div class="v ${cls}">${x ? x.len : "—"}</div><div class="s">${x ? (x.from === x.to || !x.to ? fd(x.from) : `${fd(x.from)} → ${fd(x.to)}`) : ""}</div></div>`;
  const cur = sk.current, curTxt = cur ? `${cur.len} ${cur.result === "W" ? (cur.len === 1 ? "victoria" : "victorias") : cur.result === "L" ? (cur.len === 1 ? "derrota" : "derrotas") : (cur.len === 1 ? "empate" : "empates")}` : "—";
  const tone = v => v == null || Math.abs(v - all) < 1 ? "" : v > all ? "up" : "down";
  const afterTile = (lbl, x, hint) => `<div class="kpi${x.n < min ? " few" : ""}"><div class="l">${lbl}</div><div class="v ${tone(x.winrate)}">${pctTxt(x.winrate)}</div>` +
    `<div class="s">rating ${x.rating ?? "—"} · ${x.n} partidas${hint ? " · " + hint : ""}</div></div>`;
  // Horas ordenadas de mediodía a mediodía, para que las sesiones nocturnas queden juntas
  const hours = [...d.by_hour.slice(12), ...d.by_hour.slice(0, 12)].filter(h => h.n).map(h => ({ ...h, label: String(h.hour).padStart(2, "0") + "h" }));
  box.innerHTML = `
    <div class="sess-advice ${d.advice.level}">${esc(d.advice.text)}</div>
    <div class="kpis sess-kpis">
      <div class="kpi"><div class="l">Sesiones</div><div class="v">${s.sessions}</div><div class="s">${s.matches} partidas · pausa de más de ${d.gap_min} min = sesión nueva</div></div>
      <div class="kpi"><div class="l">Partidas por sesión</div><div class="v">${fmt(s.avg_len, 1)}</div><div class="s">la más larga: ${s.longest}</div></div>
      <div class="kpi"><div class="l">Sesiones en positivo</div><div class="v">${pctTxt(s.positive)}</div><div class="s">más victorias que derrotas</div></div>
      <div class="kpi"><div class="l">Racha actual</div><div class="v ${cur?.result === "W" ? "up" : cur?.result === "L" ? "down" : ""}">${curTxt}</div><div class="s">${cur ? "desde el " + fd(cur.from) : ""}</div></div>
    </div>

    <h3 class="sess-h">Según la partida de la sesión <small>winrate · arriba o abajo de tu media (${pctTxt(all)}) · debajo: partidas · rating</small></h3>
    ${divBars(d.by_pos, all, min)}

    <div class="grid2 sess-grid">
      <div><h3 class="sess-h">Después de ganar o perder <small>siguiente partida de la misma sesión</small></h3>
        <div class="kpis sess-after">${afterTile("1.ª de la sesión", A.first)}${afterTile("Tras una victoria", A.win)}${afterTile("Tras una derrota", A.loss)}${afterTile("Tras 2 derrotas seguidas", A.loss2)}</div>
        <p class="aim-note">${A.loss.n >= min && A.win.n >= min ? (A.loss.winrate < A.win.winrate - 5
          ? `Después de perder rindes peor (${pctTxt(A.loss.winrate)} frente a ${pctTxt(A.win.winrate)}): tras una derrota, tómate un descanso antes de la siguiente.`
          : `Perder no te hunde: tras una derrota ganas el ${pctTxt(A.loss.winrate)} de las siguientes partidas.`) : "Aún hay pocas partidas para comparar."}</p>
      </div>
      <div><h3 class="sess-h">Rachas</h3>
        <div class="kpis sess-after">${streak("Mejor racha de victorias", sk.best_win, "up")}${streak("Peor racha de derrotas", sk.worst_loss, "down")}</div>
      </div>
    </div>

    <h3 class="sess-h">Por hora del día <small>hora de inicio · de mediodía a mediodía · debajo: partidas (pasa el ratón para ver el rating)</small></h3>
    ${divBars(hours, all, min, true)}
    <div class="kpis sess-blocks">${d.by_block.map(b => `<div class="kpi${b.n < min ? " few" : ""}"><div class="l">${b.label} <span>${b.range}</span></div><div class="v ${tone(b.winrate)}">${pctTxt(b.winrate)}</div><div class="s">rating ${b.rating ?? "—"} · ${b.n} partidas</div></div>`).join("")}</div>

    <h3 class="sess-h">Por día de la semana</h3>
    ${divBars(d.by_day, all, min)}

    <h3 class="sess-h">Últimas sesiones</h3>
    <div class="table-wrap"><table><thead><tr><th>Sesión</th><th class="n">Partidas</th><th class="n">V–D</th><th class="n">Rating</th><th class="n">K/D</th><th class="n">ADR</th><th class="n">Premier</th></tr></thead><tbody>
      ${d.recent.map(x => `<tr><td>${date(x.start)}${x.matches > 1 ? ` <span class="muted">→ ${new Date(x.end).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" })}</span>` : ""}</td>` +
        `<td class="n">${x.matches}${x.counted !== x.matches ? ` <span class="muted">(${x.counted})</span>` : ""}</td><td class="n"><span class="up">${x.w}</span>–<span class="down">${x.l}</span></td>` +
        `<td class="n">${x.rating ?? "—"}</td><td class="n">${x.kd ?? "—"}</td><td class="n">${x.adr ?? "—"}</td>` +
        `<td class="n">${x.premier_delta == null ? "—" : `<span class="${x.premier_delta >= 0 ? "up" : "down"}">${x.premier_delta >= 0 ? "+" : ""}${cfmtPremier(x.premier_delta)}</span>`}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="aim-note">Las columnas atenuadas tienen menos de ${min} partidas: tómalas con cautela. Los filtros de arriba (modo, mapa, últimas N) se aplican aquí también, pero el número de partida de la sesión cuenta todas las que jugaste ese día.</p>`;
}
const cfmtPremier = v => String(Math.abs(Math.round(v))).replace(/\B(?=(\d{3})+(?!\d))/g, THS()).replace(/^/, v < 0 ? "-" : "");

// ---------- Inventario de Steam valorado con CSFloat ----------
// Euros con punto en los miles desde 1.000 (Intl es-ES no agrupa los números de 4 cifras)
function eur(v) {
  if (v == null || isNaN(v)) return "—";
  const [i, d] = Math.abs(v).toFixed(2).split(".");
  return (v < 0 ? "-" : "") + i.replace(/\B(?=(\d{3})+(?!\d))/g, THS()) + DSEP() + d + " €";
}
const STEAM_IMG = "https://community.cloudflare.steamstatic.com/economy/image/";
let invShowAll = false, invPoll = null;
async function loadInventory() {
  const box = $("#inventory"), inv = await api("/api/inventory"), s = inv.snapshot, st = inv.status;
  const head = `<div class="inv-actions"><button class="btn" id="invRefresh" ${st.running ? "disabled" : ""}>${st.running ? "Actualizando…" : "Actualizar ahora"}</button>
    ${st.running ? `<span class="heat-loading" style="margin:0">${esc(st.message || "")}</span>` : st.message ? `<span class="err">${esc(st.message)}</span>` : ""}</div>`;
  if (!s) {
    box.innerHTML = `<div class="empty">Aún no se ha valorado tu inventario.</div>${head}`;
  } else {
    const items = s.data, priced = items.filter(i => i.unit_eur != null), unpriced = items.filter(i => i.unit_eur == null);
    const shown = invShowAll ? priced : priced.slice(0, 25);
    const h = inv.history, prev = h.length > 1 ? h[h.length - 2].total_eur : null, diff = prev != null ? s.total_eur - prev : null;
    box.innerHTML = `
      <div class="inv-top">
        <div class="inv-total"><div class="l">Valor total</div><div class="v">${eur(s.total_eur)}</div>
          <div class="s">${diff != null ? `<span class="${diff >= 0 ? "up" : "down"}">${diff >= 0 ? "▲ +" : "▼ "}${eur(diff)}</span> desde la última vez · ` : ""}actualizado ${date(s.at)}</div></div>
        <div class="kpi"><div class="l">Objetos</div><div class="v">${s.items}</div><div class="s">${s.priced} con precio</div></div>
        <div class="kpi"><div class="l">Objeto más caro</div><div class="v" style="font-size:calc(18px * var(--fs))">${priced[0] ? eur(priced[0].unit_eur) : "—"}</div><div class="s">${priced[0] ? esc(priced[0].name) : ""}</div></div>
        <div class="kpi"><div class="l">Cambio CSFloat</div><div class="v" style="font-size:calc(18px * var(--fs))">1 $ = ${fmt(s.eur_rate, 4)} €</div><div class="s">precio más bajo publicado</div></div>
      </div>
      ${h.length > 1 ? `<div class="inv-hist" id="invHist"></div>` : ""}
      ${head}
      <div class="table-wrap"><table class="inv-table"><thead><tr><th></th><th>Objeto</th><th class="n">Cant.</th><th class="n">Precio</th><th class="n">Total</th><th class="n">% del total</th></tr></thead><tbody>
      ${shown.map(i => `<tr><td class="inv-ico">${i.icon ? `<img src="${STEAM_IMG}${esc(i.icon)}/64fx48f" alt="" loading="lazy">` : ""}</td>
        <td><span style="color:${esc(i.color || "inherit")}">${esc(i.name)}</span>${i.tradable ? "" : ' <span class="tag" title="Aún no se puede intercambiar">bloqueado</span>'}<div class="inv-type">${esc(i.type || "")}</div></td>
        <td class="n">${i.qty}</td><td class="n">${eur(i.unit_eur)}</td><td class="n"><b>${eur(i.total_eur)}</b></td>
        <td class="n">${s.total_eur ? fmt(100 * i.total_eur / s.total_eur, 1) + " %" : "—"}</td></tr>`).join("")}
      </tbody></table></div>
      ${priced.length > 25 ? `<button class="linkbtn" id="invAll" style="margin-top:8px">${invShowAll ? "Ver solo los 25 más valiosos" : `Ver los ${priced.length} objetos con precio`}</button>` : ""}
      ${unpriced.length ? `<p class="aim-note">Sin precio en CSFloat (no se venden): ${unpriced.map(i => esc(i.name) + (i.qty > 1 ? " ×" + i.qty : "")).join(", ")}.</p>` : ""}
      <p class="aim-note">Precio = el anuncio más barato en CSFloat de cada objeto (en cuchillos Doppler es la fase más barata), convertido a euros con el cambio de CSFloat. Se actualiza solo cada 6 horas.</p>`;
    const all = $("#invAll"); if (all) all.onclick = () => { invShowAll = !invShowAll; loadInventory(); };
    if (h.length > 1 && typeof renderInvHistory === "function") renderInvHistory($("#invHist"), h);
  }
  $("#invRefresh").onclick = async () => { await fetch("/api/inventory/refresh", { method: "POST" }); loadInventory(); };
  clearTimeout(invPoll);
  if (st.running) invPoll = setTimeout(loadInventory, 2000);
}

// ---------- Secciones desplegables (se recuerda qué tienes plegado) ----------
const FOLD_KEY = "cs2fp.folds";
function readFolds() { try { return JSON.parse(localStorage.getItem(FOLD_KEY)) || {}; } catch { return {}; } }
function saveFolds(f) { try { localStorage.setItem(FOLD_KEY, JSON.stringify(f)); } catch { } }
const folds = [...document.querySelectorAll("details.fold")];
const savedFolds = readFolds();
folds.forEach(d => {
  if (d.dataset.key in savedFolds) d.open = savedFolds[d.dataset.key];
  d.addEventListener("toggle", () => {
    const f = readFolds(); f[d.dataset.key] = d.open; saveFolds(f);
    updateToggleAll();
    if (d.open && d.dataset.key === "grafico") renderChart(); // el SVG necesita su ancho real
    if (d.open && d.dataset.key === "partidas") fitMatchList();
    if (d.open && d.dataset.key === "jugadores") Jugadores.loadLatest($("#jugadoresBox"));
  });
});
if ($("#jugadoresCard").open) Jugadores.loadLatest($("#jugadoresBox"));
// Se actualiza sola cada 2 min mientras se ve (no si tienes abierto el detalle de algún jugador); en los
// 3 primeros minutos de una partida en curso, cada 3 s
setInterval(() => {
  const c = $("#jugadoresCard"), box = $("#jugadoresBox");
  if (Date.now() - (+box.dataset.t || 0) < (box.dataset.fast ? 3000 : 120000) || box._busy) return;
  if (c.open && !$("#viewStats").hidden && !document.hidden && !box.querySelector(".jg-more:not([hidden])")) {
    box._busy = true; Jugadores.loadLatest(box).finally(() => box._busy = false);
  }
}, 3000);
function updateToggleAll() {
  const b = $("#btnToggleAll"), open = folds.some(d => d.open && !d.hidden), t = I18N.t(open ? "Plegar todas las secciones" : "Desplegar todas las secciones");
  b.title = t; b.setAttribute("aria-label", t); b.classList.toggle("closed", !open);
}
$("#btnToggleAll").onclick = () => {
  const open = !folds.some(d => d.open && !d.hidden);
  folds.forEach(d => animateDetails(d, open));
};
updateToggleAll();
// ---------- Mover las secciones: se arrastra la cabecera (o Alt+↑/↓ con ella enfocada) y se recuerda el orden ----------
// Mientras arrastras, todas las secciones de esa pestaña se ven solo con su cabecera (las largas no estorban) y al
// soltar vuelven a abrirse con la que moviste en el mismo sitio. Las «half» (Mapas, Bajas por arma) van de dos en
// dos lado a lado; si una se queda sin pareja ocupa todo el ancho.
const ORDER_KEY = "cs2fp.order";
const Panels = (() => {
  const cardsOf = m => [...m.querySelectorAll(":scope > details.fold[data-key]")];
  const keysOf = m => cardsOf(m).map(d => d.dataset.key);
  const mains = [...document.querySelectorAll("main")].filter(m => cardsOf(m).length > 1);
  const defaults = new Map(mains.map(m => [m.id, keysOf(m)]));
  const read = () => { try { return JSON.parse(localStorage.getItem(ORDER_KEY)) || {}; } catch { return {}; } };
  function save(m) {
    const o = read(), k = keysOf(m);
    if (k.join() === defaults.get(m.id).join()) delete o[m.id]; else o[m.id] = k;
    try { Object.keys(o).length ? localStorage.setItem(ORDER_KEY, JSON.stringify(o)) : localStorage.removeItem(ORDER_KEY); } catch { }
  }
  function apply(m, order) {
    const cards = new Map(cardsOf(m).map(d => [d.dataset.key, d])), def = defaults.get(m.id);
    const want = (order || []).filter(k => cards.has(k));
    def.forEach((k, i) => {          // secciones nuevas (o que no estaban guardadas): detrás de la que las precedía
      if (want.includes(k)) return;
      const prev = def.slice(0, i).reverse().find(x => want.includes(x));
      want.splice(prev ? want.indexOf(prev) + 1 : 0, 0, k);
    });
    want.forEach(k => m.appendChild(cards.get(k)));
    pair(m);
  }
  function pair(m) {
    let alone = null;
    for (const c of m.children) {
      if (c.hidden) continue;
      if (!c.classList.contains("half")) { alone = null; continue; }
      if (alone) { alone.classList.remove("solo"); c.classList.remove("solo"); alone = null; }
      else { alone = c; c.classList.add("solo"); }
    }
  }
  // Posición sin transformaciones (las animaciones no confunden dónde está cada una)
  function lay(d, m) {
    const mr = m.getBoundingClientRect();
    const x = d.offsetParent === m ? d.offsetLeft + m.clientLeft : d.offsetLeft - m.offsetLeft;
    const y = d.offsetParent === m ? d.offsetTop + m.clientTop : d.offsetTop - m.offsetTop;
    return { left: mr.left + x, top: mr.top + y, width: d.offsetWidth, height: d.offsetHeight,
      right: mr.left + x + d.offsetWidth, bottom: mr.top + y + d.offsetHeight };
  }
  // Mueve y anima el resto desde donde estaban
  function flip(m, mutate, skip) {
    const others = cardsOf(m).filter(d => d !== skip && !d.hidden), before = new Map(others.map(d => [d, d.getBoundingClientRect()]));
    mutate(); pair(m);
    if (reduceMotion()) return;
    others.forEach(d => {
      const a = before.get(d), b = d.getBoundingClientRect(), dx = a.left - b.left, dy = a.top - b.top;
      if (dx || dy) d.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: 200, easing: "cubic-bezier(.2, .8, .2, 1)" });
    });
  }

  let drag = null, eatClick = false;
  const SUM = "main.panels > details.fold > summary";
  document.addEventListener("pointerdown", e => {
    if (e.button !== 0 || drag) return;
    const sum = e.target.closest(SUM);
    if (!sum || e.target.closest("button, a, input, select, textarea, label")) return;
    drag = { card: sum.parentElement, m: sum.parentElement.parentElement, x0: e.clientX, y0: e.clientY, px: e.clientX, py: e.clientY, id: e.pointerId, on: false };
  });
  addEventListener("pointermove", e => {
    if (!drag || e.pointerId !== drag.id) return;
    drag.px = e.clientX; drag.py = e.clientY;
    if (!drag.on) { if (Math.hypot(drag.px - drag.x0, drag.py - drag.y0) < 6) return; start(); }
    e.preventDefault(); move();
  });
  addEventListener("pointerup", e => { if (drag && e.pointerId === drag.id) end(false); });
  addEventListener("pointercancel", e => { if (drag && e.pointerId === drag.id) end(true); });
  addEventListener("blur", () => { if (drag) end(true); });
  // El clic que llega al soltar no debe plegar la sección
  addEventListener("click", e => { if (eatClick && e.target.closest(SUM)) { e.preventDefault(); e.stopPropagation(); } eatClick = false; }, true);

  function start() {
    const { card, m } = drag;
    drag.on = true; drag.orig = keysOf(m);
    const r0 = card.getBoundingClientRect(), grab = drag.y0 - r0.top;
    m.classList.add("sorting"); card.classList.add("dragging"); document.documentElement.classList.add("panel-drag");
    const r1 = lay(card, m), gy = Math.min(grab, r1.height - 8);   // ya solo cabeceras: que siga bajo el ratón
    scrollBy({ top: r1.top - (drag.y0 - gy), behavior: "instant" });
    const r2 = lay(card, m);
    drag.ax = drag.x0 - r2.left; drag.ay = gy;
    const loop = () => {
      if (!drag || !drag.on) return;
      const top = 130, bot = innerHeight - 60;   // la barra de arriba tapa unos 110 px
      const v = drag.py < top ? -Math.min(24, (top - drag.py) / 3) : drag.py > bot ? Math.min(24, (drag.py - bot) / 3) : 0;
      if (v) { scrollBy({ top: v, behavior: "instant" }); move(); }
      drag.raf = requestAnimationFrame(loop);
    };
    drag.raf = requestAnimationFrame(loop);
  }
  function move() {
    const { card, m, px, py } = drag;
    for (const d of cardsOf(m)) {
      if (d === card || d.hidden) continue;
      const r = lay(d, m);
      if (py < r.top - 9 || py > r.bottom + 9) continue;   // el hueco entre secciones cuenta para la más cercana
      const side = d.classList.contains("half") && !d.classList.contains("solo");
      if (side && (px < r.left || px > r.right)) continue;
      const before = side ? px < r.left + r.width / 2 : py < r.top + r.height / 2;
      const ref = before ? d : d.nextElementSibling;
      if (ref !== card && card.nextElementSibling !== ref) flip(m, () => m.insertBefore(card, ref), card);
      break;
    }
    const r = lay(card, m);
    card.style.transform = `translate(${px - drag.ax - r.left}px, ${py - drag.ay - r.top}px)`;
  }
  function end(cancel) {
    const d = drag; drag = null;
    if (!d || !d.on) return;
    cancelAnimationFrame(d.raf);
    eatClick = true; setTimeout(() => eatClick = false, 400);
    const { card, m } = d;
    if (cancel) apply(m, d.orig);
    const seen = card.getBoundingClientRect();
    card.style.transform = "";
    const top0 = lay(card, m).top;
    m.classList.remove("sorting"); card.classList.remove("dragging"); document.documentElement.classList.remove("panel-drag");
    scrollBy({ top: lay(card, m).top - top0, behavior: "instant" });   // al abrirse todo, la tuya sigue donde la soltaste
    pair(m); save(m);
    const now = card.getBoundingClientRect();
    if (!reduceMotion()) card.animate([{ transform: `translate(${seen.left - now.left}px, ${seen.top - now.top}px)` }, { transform: "none" }], { duration: 220, easing: "cubic-bezier(.2, .8, .2, 1)" });
    if (card.dataset.key === "grafico" || card.classList.contains("half")) requestAnimationFrame(() => { if (card.open && card.dataset.key === "grafico") renderChart(); });
    syncAllPills(false);
  }
  document.addEventListener("keydown", e => {
    if (drag?.on && e.key === "Escape") { e.preventDefault(); e.stopPropagation(); end(true); return; }
    if (!e.altKey || e.ctrlKey || e.shiftKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    const sum = e.target.closest?.(SUM); if (!sum) return;
    e.preventDefault();
    const card = sum.parentElement, m = card.parentElement, list = cardsOf(m).filter(d => !d.hidden);
    const j = list.indexOf(card) + (e.key === "ArrowUp" ? -1 : 1);
    if (j < 0 || j >= list.length) return;
    flip(m, () => m.insertBefore(card, e.key === "ArrowUp" ? list[j] : list[j].nextElementSibling));
    save(m); sum.focus(); sum.scrollIntoView({ block: "nearest" });
  }, true);

  const saved = read();
  mains.forEach(m => {
    m.classList.add("panels");
    cardsOf(m).forEach(d => {
      const s = d.querySelector(":scope > summary");
      s.insertAdjacentHTML("afterbegin", '<span class="pn-grip" aria-hidden="true"></span>');
      s.title ||= "Clic: plegar o desplegar · arrastra: mover la sección (también Alt+↑/↓)";
    });
    apply(m, saved[m.id]);
  });
  return {
    custom: () => Object.keys(read()).length > 0,
    reset() { try { localStorage.removeItem(ORDER_KEY); } catch { } mains.forEach(m => flip(m, () => apply(m, null))); syncAllPills(false); },
    pair: () => mains.forEach(pair),
  };
})();
// Ventana de ayuda: cómo guardar el historial de csstats.gg (la página solo trae las partidas cargadas)
$("#btnCs").onclick = async () => {
  const st = await api("/api/status").catch(() => null);
  const acc = Object.entries((st && st.accounts) || {}).sort(([a], [b]) => (b === st.active_account) - (a === st.active_account));
  const links = acc.length
    ? acc.map(([id, n]) => `<a class="btn primary sm" href="https://csstats.gg/player/${id}" target="_blank" rel="noopener">Abrir el perfil de ${esc(n)}</a>`).join(" ")
    : `<a class="btn primary sm" href="https://csstats.gg/" target="_blank" rel="noopener">Abrir csstats.gg</a> <small class="muted">(no he encontrado tu cuenta de Steam en este PC: búscate por tu nombre)</small>`;
  $("#csHelpBody").innerHTML = `<div class="dhead"><div><h3 id="csHelpT">Importar tu historial de csstats.gg</h3>
      <div class="sub">Así tendrás también las partidas que jugaste antes de instalar la app.</div></div>
      <button class="close" onclick="this.closest('dialog').close()" aria-label="Cerrar">✕</button></div>
    <ol class="cs-steps">
      <li><b>Abre tu perfil de csstats.gg</b> en el navegador. ${links}</li>
      <li><b>Ve a la pestaña «Matches»</b> (debajo de tus estadísticas).</li>
      <li><b>Baja hasta el final y pulsa «Load more»</b> una y otra vez hasta que no aparezca más.
        <span class="muted">La página solo guarda las partidas que estén cargadas: si no pulsas, solo tendrás las últimas.</span></li>
      <li><b>Pulsa Ctrl + S</b> y elige <b>«Página web, completa»</b>. Guárdala donde quieras (por ejemplo en Descargas).</li>
      <li><b>Pulsa «Elegir el archivo .html»</b> aquí abajo y selecciona la página que guardaste.</li>
    </ol>
    <p class="muted cs-note">Para actualizarlo más adelante, repite los pasos: las partidas que ya tenías no se duplican, y las que también registró la app o tienen demo se unen en una sola.</p>
    <div class="cs-actions"><button class="btn primary" id="csPick">Elegir el archivo .html</button>
      <button class="btn ghost" onclick="this.closest('dialog').close()">Cerrar</button></div>`;
  $("#csPick").onclick = () => { $("#csHelp").close(); $("#csIn").click(); };
  $("#csHelp").showModal();
};
$("#csIn").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  const fd = new FormData(); fd.append("page", f);
  toast(`Importando ${f.name}…`, 60000);
  const r = await api("/api/import-csstats", { method: "POST", body: fd });
  toast(r.message, 7000); e.target.value = "";
  if (r.ok) refresh();
};

$("#btnScan").onclick = async () => { await api("/api/scan", { method: "POST" }); toast("Buscando demos nuevas…"); setTimeout(pollStatus, 800); };
$("#btnSettings").onclick = openSettings;
$("#fileIn").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  const fd = new FormData(); fd.append("demo", f);
  toast(`Subiendo y analizando ${f.name}…`, 60000);
  const r = await api("/api/import", { method: "POST", body: fd });
  toast(r.message, 5000); e.target.value = "";
  if (r.ok) { refresh(); if (r.match_id) openMatch(r.match_id); }
};
["#fMode", "#fMap", "#fLast"].forEach(s => $(s).onchange = refresh);
$("#metricSeg").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  metric = b.dataset.m;
  $("#metricSeg").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
  renderChart();
};
document.querySelectorAll("dialog").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));
addEventListener("resize", () => { clearTimeout(renderChart._t); renderChart._t = setTimeout(renderChart, 150); });

// ---------- Pestañas: Estadísticas / Noticias ----------
const VIEWS = { stats: "#viewStats", extras: "#viewExtras", analysis: "#viewAnalysis", replay: "#viewReplay", lineups: "#viewLineups", mapas: "#viewMapas", binds: "#viewBinds", clips: "#viewClips", games: "#viewGames", logros: "#viewLogros", faceit: "#viewFaceit", visor3d: "#viewVisor3d", news: "#viewNews" };
const VIEW_TITLES = { stats: "Estadísticas", extras: "Extras", analysis: "Análisis", replay: "Replay", lineups: "Lineups", mapas: "Mapas", binds: "Binds", clips: "Clips", games: "Minijuegos", logros: "Logros", faceit: "FACEIT", visor3d: "Visor 3D", news: "Noticias" };
let curView = null, viewTimer = null;
// Apariencia → «Reducir animaciones» (clase rm) o la opción de Windows
const reduceMotion = () => document.documentElement.classList.contains("rm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
function showView() {
  const game = location.hash.startsWith("#minijuegos") ? location.hash.split("/")[1] || "" : null;
  const v = game !== null ? "games" : { "#noticias": "news", "#logros": "logros", "#faceit": "faceit", "#visor3d": "visor3d", "#extras": "extras", "#replay": "replay", "#lineups": "lineups", "#mapas": "mapas", "#binds": "binds", "#analisis": "analysis", "#clips": "clips" }[location.hash] || "stats";
  const prev = curView;
  curView = v;
  // La pastilla del menú lateral se desliza ya; la página sale y entra con una transición corta
  $("#tabs").querySelectorAll("a[data-view]").forEach(a => a.classList.toggle("on", a.dataset.view === v));
  if (matchMedia("(max-width: 640px)").matches) {   // móvil: la barra de abajo enseña la pestaña elegida
    const on = $("#tabs").querySelector("a.on");
    if (on) on.scrollIntoView({ block: "nearest", inline: "center", behavior: reduceMotion() ? "auto" : "smooth" });
  }
  $("#side").classList.toggle("an-open", v === "analysis");
  $("#side").classList.toggle("clips-open", v === "clips");
  $("#side").classList.toggle("binds-open", v === "binds");
  $("#side").classList.toggle("games-open", v === "games");
  // Minijuegos: cada juego es su propia página; se monta al entrar y se desmonta (guardando) al salir
  const title = v === "games" ? Minijuegos.show(game) : (Minijuegos.hide(), VIEW_TITLES[v]);
  $("#pageTitle").textContent = title;
  document.title = `${title} · CS2 STATS`;
  const apply = () => {
    Object.entries(VIEWS).forEach(([k, sel]) => { $(sel).hidden = k !== v; $(sel).classList.remove("view-out"); });
    const fb = $("#filtersBar"), fbWas = fb.hidden;
    fb.hidden = v === "news" || v === "replay" || v === "lineups" || v === "mapas" || v === "binds" || v === "games" || v === "logros" || v === "faceit" || v === "visor3d";
    if (window.Replay) Replay.visible(v === "replay");
    if (window.Lineups) Lineups.visible(v === "lineups");
    if (window.Mapas) Mapas.visible(v === "mapas");
    if (window.Binds) Binds.visible(v === "binds");
    document.body.dataset.view = v;
    if (prev && prev !== v && !reduceMotion()) {
      const enter = [$(VIEWS[v])];
      if (fbWas && !fb.hidden) enter.push(fb);
      enter.forEach(el => { el.classList.remove("view-in"); void el.offsetWidth; el.classList.add("view-in"); });
    }
    if (v === "news") loadNews();
    else if (v === "logros") { if (typeof loadLogros === "function") loadLogros(); }
    else if (v === "faceit") { if (typeof loadFaceit === "function") loadFaceit(); }
    else if (v === "visor3d") { if (typeof loadVisor3d === "function") loadVisor3d(); }
    else if (v === "extras") { if (extrasDirty) loadExtras(); }
    else if (v === "analysis") { if (typeof loadAnalysis === "function" && analysisDirty) loadAnalysis(); }
    else if (v === "clips") { if (typeof loadClips === "function" && clipsDirty) loadClips(); }
    else renderChart();
  };
  clearTimeout(viewTimer);
  if (prev && prev !== v && !reduceMotion()) {
    $(VIEWS[prev]).classList.add("view-out");
    if (!$("#filtersBar").hidden && (v === "news" || v === "replay" || v === "lineups" || v === "mapas" || v === "binds" || v === "games" || v === "logros" || v === "faceit" || v === "visor3d")) $("#filtersBar").classList.add("view-out");
    viewTimer = setTimeout(() => { $("#filtersBar").classList.remove("view-out"); apply(); }, 140);
  } else apply();
}
addEventListener("hashchange", showView);

// ---------- Pastilla deslizante estilo iOS en pestañas y selectores (.tabs y .seg) ----------
// Una sola «pastilla» por grupo que se mueve hasta el botón activo. Si el grupo se vuelve a dibujar
// (p. ej. al cambiar de rango), sale desde donde estaba antes para que el cambio también se anime.
const pillLast = new Map();
function pillKey(g) {
  if (g.id) return g.id;
  const host = g.closest("[id]");
  return (host ? host.id : "doc") + ":" + [...(host || document).querySelectorAll(".seg, .tabs")].indexOf(g);
}
// Menú lateral: los apartados de Análisis y Clips se pliegan/despliegan animando la altura (.34 s). Si la
// pastilla midiera el botón a mitad de esa animación, acabaría en otro sitio (al bajar de Análisis a Replay
// se quedaba en Noticias). Se mide dónde quedará: los apartados se ponen un instante en su estado final
// sin animación y luego siguen animándose desde donde iban.
function sideTop(g, on) {
  if (g.id !== "tabs") return on.offsetTop;
  const subs = [...g.querySelectorAll(":scope > .side-sub")];
  const now = subs.map(el => { const cs = getComputedStyle(el); return [cs.maxHeight, cs.marginTop, cs.marginBottom]; });
  subs.forEach(el => { el.style.transition = "none"; el.style.maxHeight = el.style.marginTop = el.style.marginBottom = ""; });
  const y = on.offsetTop;
  subs.forEach((el, i) => { [el.style.maxHeight, el.style.marginTop, el.style.marginBottom] = now[i]; });
  void g.offsetHeight;
  subs.forEach(el => { el.style.transition = ""; });
  void g.offsetHeight;
  subs.forEach(el => { el.style.maxHeight = el.style.marginTop = el.style.marginBottom = ""; });
  return y;
}
function syncPill(g, animate = true) {
  const on = [...g.children].find(c => c.classList.contains("on") && !c.classList.contains("seg-pill"));
  let pill = [...g.children].find(c => c.classList.contains("seg-pill"));
  if (!on || !on.offsetWidth) { if (pill) pill.style.opacity = "0"; return; }
  const key = pillKey(g), box = { x: on.offsetLeft, y: sideTop(g, on), w: on.offsetWidth, h: on.offsetHeight };
  if (!pill) {
    pill = document.createElement("span");
    pill.className = "seg-pill"; pill.setAttribute("aria-hidden", "true");
    g.prepend(pill); g.classList.add("has-pill");
    const last = pillLast.get(key);
    pill.style.transition = "none";
    const from = last || box;
    pill.style.transform = `translate(${from.x}px, ${from.y}px)`; pill.style.width = from.w + "px"; pill.style.height = from.h + "px";
    void pill.offsetWidth;
    pill.style.transition = "";
    if (!last) animate = false;
  }
  const t = `translate(${box.x}px, ${box.y}px)`;
  if (pill.style.transform === t && pill.style.width === box.w + "px" && pill.style.opacity !== "0") { pillLast.set(key, box); return; }
  if (!animate || reduceMotion()) pill.style.transition = "none";
  pill.style.transform = t; pill.style.width = box.w + "px"; pill.style.height = box.h + "px"; pill.style.opacity = "1";
  if (!animate || reduceMotion()) { void pill.offsetWidth; pill.style.transition = ""; }
  pillLast.set(key, box);
}
// Una sola colocación por fotograma. Antes cada aviso cancelaba la anterior: con avisos en todos los
// fotogramas (la Replay) nunca llegaba a hacerse y la pastilla se quedaba donde estaba.
let pillRaf = 0, pillAnim = true;
function syncAllPills(animate = true) {
  if (pillRaf) { pillAnim = pillAnim && animate; return; }
  pillAnim = animate;
  pillRaf = requestAnimationFrame(() => {
    pillRaf = 0;
    const a = pillAnim;
    document.querySelectorAll(".seg, .tabs").forEach(g => syncPill(g, a));
  });
}
// ¿Cambió de verdad? Poner un atributo con el mismo valor también avisa
const realChange = m => m.type !== "attributes" || m.oldValue !== m.target.getAttribute(m.attributeName);
new MutationObserver(all => {
  const muts = all.filter(realChange);
  // Algo que estaba oculto aparece (pestaña, sección desplegada): colocar sin animar
  if (muts.some(m => m.type === "attributes" && (m.attributeName === "hidden" || m.attributeName === "open"))) { syncAllPills(false); return; }
  if (muts.some(m => m.type === "childList" ? [...m.addedNodes].some(n => n.nodeType === 1 && (n.matches?.(".seg, .tabs, .seg *, .tabs *") || n.querySelector?.(".seg, .tabs")))
    : m.target.parentElement?.matches?.(".seg, .tabs"))) syncAllPills(true);
}).observe(document.body, { subtree: true, childList: true, attributes: true, attributeOldValue: true, attributeFilter: ["class", "hidden", "open"] });
addEventListener("resize", () => syncAllPills(false));
document.fonts?.ready.then(() => syncAllPills(false));

// ---------- Secciones desplegables (<details>): abrir y cerrar animando la altura ----------
const FOLD_MS = 320, FOLD_EASE = "cubic-bezier(.32, 1, .4, 1)";
// Altura, relleno y margen del título se animan juntos en una sola animación (antes el relleno y el margen
// iban por CSS y la altura final se medía a mitad de su transición: al terminar la sección daba un saltito).
function animateDetails(d, open) {
  if (d.open === open && !d._anim) return;
  const sum = d.querySelector(":scope > summary");
  const stop = () => { (d._anims || []).forEach(a => a.cancel()); d._anims = null; d._anim = null; };
  if (reduceMotion() || !d.offsetParent || !sum) { stop(); d.classList.remove("is-closing"); d.style.overflow = ""; d.open = open; return; }
  const box = () => { const cs = getComputedStyle(d); return { height: d.getBoundingClientRect().height + "px", paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom }; };
  // Punto de partida = lo que se ve ahora (también si estaba a mitad de otra animación)
  const from = box(), fromMb = getComputedStyle(sum).marginBottom;
  stop();
  d.classList.toggle("is-closing", !open);
  let to;
  if (open) { d.open = true; to = box(); }
  else {  // altura cerrada calculada sin quitar el contenido (quitarlo y ponerlo reiniciaba su animación)
    const cs = getComputedStyle(d), r = d.getBoundingClientRect(), sr = sum.getBoundingClientRect();
    to = { height: (sr.bottom + parseFloat(getComputedStyle(sum).marginBottom) - r.top + parseFloat(cs.paddingBottom) + parseFloat(cs.borderBottomWidth)) + "px",
      paddingTop: cs.paddingTop, paddingBottom: cs.paddingBottom };
  }
  const toMb = getComputedStyle(sum).marginBottom, opt = { duration: FOLD_MS, easing: FOLD_EASE };
  d.style.overflow = "hidden";
  const a = d.animate([from, to], opt);
  d._anims = [a, sum.animate([{ marginBottom: fromMb }, { marginBottom: toMb }], opt)];
  if (!open) [...d.children].forEach(c => c !== sum && d._anims.push(
    c.animate([{ opacity: getComputedStyle(c).opacity, transform: "none" }, { opacity: 0, transform: "translateY(-4px)" }], { duration: 200, easing: "ease", fill: "forwards" })));
  d._anim = a;
  a.onfinish = () => {
    if (!open) d.open = false;
    d.classList.remove("is-closing");
    d.style.overflow = "";
    stop();
    syncAllPills(false);
  };
}
document.addEventListener("click", e => {
  const s = e.target.closest("details > summary");
  if (!s || e.target.closest("summary a, summary button, summary input, summary select, summary label")) return;
  e.preventDefault();
  const d = s.parentElement;
  animateDetails(d, d._anim ? d.classList.contains("is-closing") : !d.open);
});

// ---------- Listas desplegables: el <select> de Windows no se puede animar, así que se dibuja uno propio ----------
// El <select> original se queda (oculto) y sigue siendo el que guarda el valor y lanza «change».
let ddOpen = null;
function enhanceSelect(sel) {
  if (sel._dd || sel.multiple || sel.size > 1 || sel.closest(".dd")) return;
  sel._dd = true;
  const wrap = document.createElement("span"); wrap.className = "dd";
  sel.parentNode.insertBefore(wrap, sel); wrap.append(sel);
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "dd-btn";
  btn.setAttribute("aria-haspopup", "listbox"); btn.setAttribute("aria-expanded", "false");
  const lbl = sel.closest("label");
  if (lbl) {
    btn.setAttribute("aria-label", lbl.childNodes[0]?.textContent?.trim() || "Opciones");
    // Un clic en la etiqueta (p. ej. a la derecha del botón) activaba el <select> oculto y salía la lista de Windows
    lbl.addEventListener("click", e => { if (!wrap.contains(e.target) || e.target === sel) { e.preventDefault(); if (e.target !== lbl || e.detail) btn.click(); } });
    sel.addEventListener("mousedown", e => { e.preventDefault(); btn.click(); });
  }
  wrap.append(btn);
  sel.classList.add("dd-native"); sel.tabIndex = -1; sel.setAttribute("aria-hidden", "true");
  sel._ddSync = () => {
    const t = sel.selectedOptions[0]?.textContent ?? "";
    if (btn.textContent !== t) { btn.textContent = t; btn.title = t; }
    if (btn.disabled !== sel.disabled) btn.disabled = sel.disabled;
  };
  sel._ddSync();
  sel.addEventListener("change", sel._ddSync);
  btn.addEventListener("click", () => (ddOpen && ddOpen.sel === sel) ? closeDD() : openDD(sel, btn));
  btn.addEventListener("keydown", e => {
    if (["ArrowDown", "ArrowUp"].includes(e.key) && !ddOpen) { e.preventDefault(); openDD(sel, btn); }
  });
}
function openDD(sel, btn) {
  closeDD(true);
  const opts = [...sel.options];
  const pop = document.createElement("div");
  pop.className = "dd-pop"; pop.setAttribute("role", "listbox"); pop.tabIndex = -1;
  let grp = null;   // los grupos (<optgroup>) salen como títulos
  pop.innerHTML = opts.map((o, i) => {
    const g = o.parentElement.tagName === "OPTGROUP" ? o.parentElement : null;
    const head = g && g !== grp ? `<div class="dd-grp" role="presentation">${esc(g.label)}</div>` : "";
    grp = g;
    return head + `<div class="dd-opt${g ? " in-grp" : ""}" role="option" data-i="${i}" aria-selected="${o.selected}"${o.disabled ? ' aria-disabled="true"' : ""}>${esc(o.textContent)}</div>`;
  }).join("");
  document.body.append(pop);
  const r = btn.getBoundingClientRect();
  pop.style.minWidth = r.width + "px"; pop.style.maxWidth = Math.max(r.width, 420) + "px";
  const below = innerHeight - r.bottom, h = Math.min(pop.scrollHeight, 320);
  const up = below < h + 12 && r.top > below;
  pop.classList.toggle("up", up);
  pop.style.left = Math.max(8, Math.min(r.left, innerWidth - pop.offsetWidth - 8)) + "px";
  pop.style.top = (up ? r.top - h - 6 : r.bottom + 6) + "px";
  btn.setAttribute("aria-expanded", "true");
  let active = Math.max(0, sel.selectedIndex);
  const items = [...pop.querySelectorAll(".dd-opt")];
  const setActive = i => {
    active = Math.max(0, Math.min(items.length - 1, i));
    items.forEach((el, j) => el.classList.toggle("active", j === active));
    items[active]?.scrollIntoView({ block: "nearest" });
  };
  setActive(active);
  const choose = i => {
    const o = opts[i]; if (!o || o.disabled) return;
    const changed = sel.selectedIndex !== i;
    sel.selectedIndex = i;
    closeDD();
    btn.focus();
    if (changed) sel.dispatchEvent(new Event("change", { bubbles: true }));
    sel._ddSync();
  };
  pop.addEventListener("click", e => { const o = e.target.closest(".dd-opt"); if (o) choose(+o.dataset.i); });
  pop.addEventListener("mousemove", e => { const o = e.target.closest(".dd-opt"); if (o && +o.dataset.i !== active) setActive(+o.dataset.i); });
  const onKey = e => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive(active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive(active - 1); }
    else if (e.key === "Home") { e.preventDefault(); setActive(0); }
    else if (e.key === "End") { e.preventDefault(); setActive(items.length - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(active); }
    else if (e.key === "Escape" || e.key === "Tab") { closeDD(); if (e.key === "Escape") { e.preventDefault(); btn.focus(); } }
  };
  const onDoc = e => { if (!pop.contains(e.target) && e.target !== btn) closeDD(); };
  const onScroll = e => { if (!pop.contains(e.target)) closeDD(); };
  document.addEventListener("keydown", onKey, true);
  setTimeout(() => document.addEventListener("mousedown", onDoc, true));
  addEventListener("scroll", onScroll, true); addEventListener("resize", onScroll);
  ddOpen = { sel, btn, pop, off: () => {
    document.removeEventListener("keydown", onKey, true); document.removeEventListener("mousedown", onDoc, true);
    removeEventListener("scroll", onScroll, true); removeEventListener("resize", onScroll);
  } };
}
function closeDD(instant) {
  if (!ddOpen) return;
  const { btn, pop, off } = ddOpen;
  ddOpen = null; off();
  btn.setAttribute("aria-expanded", "false");
  if (instant || reduceMotion()) { pop.remove(); return; }
  pop.classList.add("closing");
  setTimeout(() => pop.remove(), 150);
}
function enhanceAllSelects(root = document) { root.querySelectorAll("select").forEach(enhanceSelect); }
enhanceAllSelects();
new MutationObserver(muts => {
  for (const m of muts) for (const n of m.addedNodes) {
    if (n.nodeType !== 1) continue;
    if (n.tagName === "SELECT") enhanceSelect(n); else if (n.querySelector?.("select")) enhanceAllSelects(n);
  }
}).observe(document.body, { subtree: true, childList: true });
// El código también cambia el valor directamente (p. ej. al pulsar un mapa): el botón lo refleja
setInterval(() => document.querySelectorAll("select.dd-native").forEach(s => s._ddSync?.()), 400);

// ---------- Noticias ----------
const SECTION_ES = {
  maps: "Mapas", map: "Mapas", misc: "Varios", gameplay: "Jugabilidad", animation: "Animación", animations: "Animación",
  audio: "Sonido", sound: "Sonido", ui: "Interfaz", "user interface": "Interfaz", hud: "HUD", weapons: "Armas",
  items: "Objetos", inventory: "Inventario", premier: "Premier", competitive: "Competitivo", matchmaking: "Emparejamiento",
  "map pool": "Mapas activos", "map scripting": "Scripts de mapas", graphics: "Gráficos", rendering: "Gráficos",
  network: "Red", networking: "Red", "anti-cheat": "Antitrampas", "x-ray scanner": "Rayos X", economy: "Economía",
  "game modes": "Modos de juego", "workshop tools": "Herramientas del Workshop", "workshop": "Workshop", "cs2 workshop": "Workshop",
  stability: "Estabilidad", performance: "Rendimiento", general: "General", movement: "Movimiento", demos: "Demos",
  "steam workshop": "Workshop", spectating: "Espectador", "spectator": "Espectador", input: "Controles", controls: "Controles",
};
const IMPORTANT = /gameplay|weapon|map|premier|competitive|matchmaking|economy|movement|anti-cheat|game mode|items|x-ray/i;
const secName = s => SECTION_ES[(s || "").trim().toLowerCase()] || (s || "General").trim().replace(/\b\w/g, c => c.toUpperCase()).replace(/\B\w+/g, w => w.toLowerCase());
const newsDate = ts => new Date(ts * 1000).toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" });
const ago = ts => {
  const d = Math.round((Date.now() / 1000 - ts) / 86400);
  return d <= 0 ? "hoy" : d === 1 ? "ayer" : d < 30 ? `hace ${d} días` : d < 60 ? "hace 1 mes" : `hace ${Math.round(d / 30)} meses`;
};
// Lee las notas (HTML ya saneado por el servidor) como [{sec, sub, text}]
function patchItems(html) {
  const div = document.createElement("div"); div.innerHTML = html;
  const out = []; let sec = "General", sub = null;
  div.childNodes.forEach(n => {
    if (n.nodeName === "H4" || n.nodeName === "H3") { sec = n.textContent.trim(); sub = null; }
    else if (n.nodeName === "P") { const t = n.textContent.trim(); if (t && t.length < 60) sub = t; }
    else if (n.nodeName === "UL" || n.nodeName === "OL") n.querySelectorAll(":scope > li").forEach(li => {
      const t = li.textContent.trim(); if (t) out.push({ sec, sub, text: t });
    });
  });
  return out;
}
function patchHtml(items) {
  const groups = [];
  items.forEach(it => {
    let g = groups.find(x => x.sec === it.sec);
    if (!g) groups.push(g = { sec: it.sec, items: [] });
    g.items.push(it);
  });
  groups.sort((a, b) => IMPORTANT.test(b.sec) - IMPORTANT.test(a.sec));
  return groups.map(g => `<div class="patch-sec${IMPORTANT.test(g.sec) ? " imp" : ""}"><h4>${esc(secName(g.sec))} <small>${g.items.length}</small></h4><ul>` +
    g.items.map((it, i) => `${it.sub && it.sub !== g.items[i - 1]?.sub ? `<li class="sub">${esc(it.sub)}</li>` : ""}<li>${esc(it.text)}</li>`).join("") + `</ul></div>`).join("");
}

function impGroups(items) {
  const gs = [];
  items.forEach(it => {
    let g = gs.find(x => x.date === it.date && x.sec === it.sec && x.sub === it.sub);
    if (!g) gs.push(g = { date: it.date, sec: it.sec, sub: it.sub, items: [] });
    g.items.push(it.text);
  });
  return gs.slice(0, 8);
}
let newsLoaded = 0;
async function loadNews() {
  if (Date.now() - newsLoaded < 10 * 60 * 1000) return;
  newsLoaded = Date.now();
  loadMarketCap();
  try { newsData = await api("/api/news"); } catch { newsLoaded = 0; $("#newsTop").innerHTML = `<div class="empty">No se pudieron cargar las noticias.</div>`; return; }
  renderNews();
}
let newsData = null, newsOriginal = I18N.lang !== "es";   // en inglés, las notas de Valve tal cual
function renderNews() {
  const d = newsData;
  const tr = n => newsOriginal && n.html_en ? { ...n, title: n.title_en, html: n.html_en } : n;
  const v = d.version || {}, all = (d.news || []).map(tr);
  const translated = (d.news || []).some(n => n.lang === "es");
  const updates = all.filter(n => n.update), other = all.filter(n => !n.update);
  const last = updates[0];
  const items = last ? patchItems(last.html) : [];
  // Cambios importantes de las últimas actualizaciones (último mes)
  const recentImp = updates.filter(u => Date.now() / 1000 - u.date < 31 * 86400)
    .flatMap(u => patchItems(u.html).filter(it => IMPORTANT.test(it.sec)).map(it => ({ ...it, date: u.date })));
  const vDate = v.date ? new Date(v.date) : null;
  $("#newsTop").innerHTML = `
    <div class="ver-head">
      <div class="ver-main">
        <div class="ver-label">Versión instalada de Counter-Strike 2</div>
        <div class="ver-num">${esc(v.patch || "—")}</div>
        <div class="ver-meta">${vDate && !isNaN(vDate) ? `Compilada el ${vDate.toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" })} · ` : ""}build ${esc(v.client || "?")}
          ${v.up_to_date === true ? `<span class="pill ok">Al día</span>` : v.up_to_date === false ? `<span class="pill warn">Hay una actualización: abre Steam</span>` : ""}</div>
      </div>
      ${last ? `<div class="ver-last">
        <div class="ver-label">Última actualización</div>
        <div class="ver-title">${esc(last.title)}</div>
        <div class="ver-meta">${newsDate(last.date)} · ${ago(last.date)} · ${items.length} cambios</div>
        <div class="chips">${(last.sections || []).map(s => `<span class="chip${IMPORTANT.test(s.name) ? " imp" : ""}">${esc(secName(s.name))} ${s.n}</span>`).join("")}</div>
      </div>` : ""}
    </div>
    ${last ? `<div class="news-cols">
      <div><h3 class="news-h">Qué trae <a class="ext" href="${esc(last.url)}" target="_blank" rel="noopener">ver en Steam ↗</a></h3>
        <div class="patch">${items.length ? patchHtml(items) : `<div class="patch-raw">${last.html}</div>`}</div></div>
      <div><h3 class="news-h">Cambios importantes <small>último mes</small></h3>
        ${recentImp.length ? `<div class="imp-list">${impGroups(recentImp).map(g => `<div class="imp-g"><div class="imp-h"><span class="chip imp">${esc(secName(g.sec))}${g.sub ? " · " + esc(g.sub) : ""}</span><small>${newsDate(g.date)}</small></div>` +
          `<ul>${g.items.slice(0, 4).map(t => `<li>${esc(t)}</li>`).join("")}${g.items.length > 4 ? `<li class="more">y ${g.items.length - 4} más</li>` : ""}</ul></div>`).join("")}</div>`
          : `<div class="empty">Sin cambios de jugabilidad, mapas o armas en el último mes.</div>`}
      </div>
    </div>
    <p class="note">${I18N.lang !== "es" ? "Notas oficiales de Valve." : translated
      ? `Notas oficiales de Valve ${newsOriginal ? "en su idioma original (inglés)" : "traducidas al español en tu PC (traducción automática)"} · <a href="#" id="newsLang">${newsOriginal ? "ver en español" : "ver original en inglés"}</a>`
      : "Notas oficiales de Valve (en inglés: no se pudo cargar el traductor)."}
      · Se actualiza sola cada 6 horas${d.refreshed ? ` · última vez ${new Date(d.refreshed).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : ""}</p>` : ""}
    ${d.error ? `<div class="empty">${esc(d.error)}</div>` : ""}`;
  $("#newsUpdates").innerHTML = updates.slice(1).map(u => {
    const its = patchItems(u.html);
    return `<details class="upd"><summary><b>${esc(u.title)}</b><span>${newsDate(u.date)} · ${its.length} cambios</span>` +
      `<span class="chips">${(u.sections || []).map(s => `<span class="chip${IMPORTANT.test(s.name) ? " imp" : ""}">${esc(secName(s.name))} ${s.n}</span>`).join("")}</span></summary>` +
      `<div class="patch">${its.length ? patchHtml(its) : `<div class="patch-raw">${u.html}</div>`}</div></details>`;
  }).join("") || `<div class="empty">No hay más actualizaciones recientes.</div>`;
  $("#newsOther").innerHTML = other.map(n => `<details class="news-card">
      <summary>${n.image ? `<img src="${esc(n.image)}" alt="" loading="lazy">` : ""}<div><b>${esc(n.title)}</b><span>${newsDate(n.date)}</span></div></summary>
      <div class="patch-raw">${n.html}</div><a class="ext" href="${esc(n.url)}" target="_blank" rel="noopener">Abrir en Steam ↗</a></details>`).join("")
    || `<div class="empty">No hay otras noticias recientes.</div>`;
  const lang = $("#newsLang");
  if (lang) lang.onclick = e => { e.preventDefault(); newsOriginal = !newsOriginal; renderNews(); };
}
// Toda la pestaña se renueva cada 6 horas (el servidor también la recarga en segundo plano)
setInterval(() => {
  if (Date.now() - newsLoaded > 6 * 3600e3) { newsLoaded = 0; if (location.hash === "#noticias") loadNews(); }
}, 10 * 60 * 1000);

// ---------- Market cap ----------
let capData = null, capRange = "30d", capSource = null, capLog = false;
const CAP_RANGES = { "24h": 1, "7d": 7, "30d": 30, "90d": 90, "1a": 365, "5a": 1826, Todo: 1e5 };
const bigEur = v => {
  const a = Math.abs(v), s = v < 0 ? "-" : "";
  const dot = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, THS());
  if (a >= 1e9) return `${s}${dec(a / 1e9, 2)} mil M €`;
  if (a >= 1e6) return `${s}${dot(Math.round(a / 1e6))} M €`;
  return `${s}${dot(Math.round(a))} €`;
};
async function loadMarketCap(force) {
  const q = new URLSearchParams(); if (force) q.set("force", "1"); if (capSource) q.set("source", capSource);
  try { capData = await api("/api/marketcap?" + q); }
  catch { $("#marketCap").innerHTML = `<div class="empty">No se pudo cargar el market cap.</div>`; return; }
  capSource = capData.source;
  renderMarketCap();
}
function capImportBox() {
  const d = capData || {};
  return `<details class="cap-import"${d.sources?.some(s => s.id === "pricempire") ? "" : " open"}>
    <summary>${d.sources?.some(s => s.id === "pricempire") ? "Actualizar el historial de Pricempire" : "Importar el historial desde 2013 (CS:GO) de Pricempire"}</summary>
    <ol>
      <li>Abre <a href="${esc(d.import_url || "#")}" target="_blank" rel="noopener">este enlace de Pricempire</a> en tu navegador (verás un texto largo con datos).</li>
      <li>Guárdalo con <b>Ctrl+S</b> (por ejemplo «pricempire.json»).</li>
      <li><label class="btn primary">Importar el archivo<input id="capFile" type="file" accept=".json,.txt,application/json" hidden></label></li>
    </ol>
    <p class="note">Pricempire no deja que la app lo descargue sola (solo responde a navegadores), por eso se hace así. Puedes repetirlo cuando quieras para actualizarlo.</p>
  </details>`;
}
function renderMarketCap() {
  const el = $("#marketCap"), d = capData;
  if (!d?.points?.length) { el.innerHTML = `<div class="empty">${esc(d?.error || "Sin datos del mercado.")}</div>`; return; }
  const rate = d.eur_rate || 1, cur = d.eur_rate ? "€" : "$";
  const money = v => d.eur_rate ? bigEur(v * rate) : "$" + (v / 1e9).toFixed(2) + "B";
  const full = v => String(Math.round(v * rate)).replace(/\B(?=(\d{3})+(?!\d))/g, THS()) + " " + cur;
  const tile = (lbl, c) => c ? `<div class="cap-tile ${c.pct >= 0 ? "up" : "down"}"><span>${lbl}</span>` +
    `<b>${c.pct >= 0 ? "▲ +" : "▼ "}${dec(c.pct, 2)}%</b><small>${c.abs >= 0 ? "+" : ""}${money(c.abs)}</small></div>`
    : `<div class="cap-tile"><span>${lbl}</span><b>—</b></div>`;
  const ch = d.changes || {};
  const fdate = s => new Date(s).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
  const srcNote = d.source === "pricempire"
    ? `Fuente: Pricempire (valor de todas las skins existentes, historial diario desde ${fdate(d.points[0].t)}). Importado ${d.fetched ? fdate(d.fetched) : ""}: para tener los últimos días, vuelve a importarlo.`
    : `Fuente: cs2cap.com (valor de cada skin × unidades en circulación, 41 mercados). Se actualiza sola cada 6 horas · actualizado ${d.fetched ? new Date(d.fetched).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—"} · <a href="#" id="capRefresh">actualizar</a>`;
  el.innerHTML = `
    <div class="cap-head">
      <div><div class="ver-label">Valor total del mercado · ${esc(d.source_name)}</div><div class="cap-val">${full(d.last.cap)}</div>
        <div class="ver-meta">${d.eur_rate ? `$${dec(d.last.cap / 1e9, 3)} mil M · ` : ""}${d.last.vol ? `volumen 24h ${money(d.last.vol)} · ` : ""}máximo histórico ${money(d.ath.cap)} (${fdate(d.ath.t)})</div></div>
      <div class="cap-tiles">${tile("Día", ch.day)}${tile("Semana", ch.week)}${tile("Mes", ch.month)}</div>
    </div>
    <div class="card-head">
      <div class="seg" id="capSrc">${(d.sources || []).map(s => `<button data-s="${s.id}"${s.id === d.source ? ' class="on"' : ""} title="Desde ${fdate(s.from)}">${esc(s.name)} <small>${s.from.slice(0, 4)}–</small></button>`).join("")}</div>
      <div class="seg" id="capSeg">${Object.keys(CAP_RANGES).map(k => `<button data-r="${k}"${k === capRange ? ' class="on"' : ""}>${k}</button>`).join("")}
        <button id="capLog" class="${capLog ? "on" : ""}" title="Escala logarítmica: útil para ver años de crecimiento">log</button></div></div>
    <div id="capChart" class="chart"></div>
    <p class="note">${srcNote}${d.error ? ` · ${esc(d.error)}` : ""}. Las fuentes usan métodos distintos, por eso sus totales no coinciden.</p>
    ${capImportBox()}`;
  $("#capSeg").onclick = e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.id === "capLog") capLog = !capLog; else capRange = b.dataset.r;
    renderMarketCap();
  };
  $("#capSrc").onclick = e => { const b = e.target.closest("button"); if (!b || b.dataset.s === capSource) return; capSource = b.dataset.s; loadMarketCap(); };
  $("#capRefresh")?.addEventListener("click", e => { e.preventDefault(); loadMarketCap(true); });
  $("#capFile").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    const r = await fetch("/api/marketcap/import", { method: "POST", body: fd }).then(x => x.json()).catch(() => ({ message: "Error al subir" }));
    toast(r.ok ? `Historial importado: ${r.points} días (${r.from} → ${r.to})` : r.message || "No se pudo importar", 7000);
    if (r.ok) { capSource = "pricempire"; capRange = "Todo"; loadMarketCap(); }
  };
  drawCapChart(money);
}
function drawCapChart(money) {
  const el = $("#capChart"), all = capData.points, rate = capData.eur_rate || 1;
  const lastT = new Date(all[all.length - 1].t).getTime();
  let pts = all.filter(p => new Date(p.t).getTime() >= lastT - CAP_RANGES[capRange] * 86400e3);
  // Rangos largos: un punto por día (el último de cada día)
  if (CAP_RANGES[capRange] > 7) { const by = new Map(); pts.forEach(p => by.set(p.t.slice(0, 10), p)); pts = [...by.values()]; }
  // Varios años: un punto por semana (y siempre el último) para que el gráfico vaya fluido
  const spanDays = pts.length > 1 ? (new Date(pts[pts.length - 1].t) - new Date(pts[0].t)) / 86400e3 : 0;
  if (spanDays > 730) pts = pts.filter((p, i) => i % 7 === 0 || i === pts.length - 1);
  if (pts.length < 2) { el.innerHTML = `<div class="empty">Pocos datos en este rango${capSource === "pricempire" && CAP_RANGES[capRange] <= 1 ? " (Pricempire guarda un dato por día)" : ""}.</div>`; return; }
  const W = el.clientWidth || 800, H = el.clientHeight || 240, P = { l: 74, r: 12, t: 12, b: 26 };
  const vals = pts.map(p => p.cap * rate);
  const log = capLog;
  const f = v => log ? Math.log10(Math.max(v, 1)) : v;
  let lo = Math.min(...vals.map(f)), hi = Math.max(...vals.map(f)); const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.01; lo -= pad; hi += pad;
  const t0 = new Date(pts[0].t).getTime(), t1 = new Date(pts[pts.length - 1].t).getTime();
  const x = t => P.l + ((new Date(t).getTime() - t0) / (t1 - t0)) * (W - P.l - P.r);
  const y = v => P.t + (1 - (f(v) - lo) / (hi - lo)) * (H - P.t - P.b);
  const up = vals[vals.length - 1] >= vals[0];
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Market cap de las skins de CS2">
    <defs><linearGradient id="capFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--neon)" stop-opacity=".35"/><stop offset="1" stop-color="var(--neon)" stop-opacity="0"/></linearGradient></defs>`;
  let ticks;
  if (log) {  // 1, 2, 5 × potencias de 10 dentro del rango
    ticks = [];
    for (let e = Math.floor(lo); e <= Math.ceil(hi); e++) for (const m of [1, 2, 5]) { const v = m * 10 ** e; if (Math.log10(v) >= lo && Math.log10(v) <= hi) ticks.push(v); }
    if (ticks.length > 7) ticks = ticks.filter(v => /^1/.test(String(v)));
  } else ticks = niceTicks(lo, hi, 4);
  for (const t of ticks) s += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/>` +
    `<text x="${P.l - 8}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${bigEur(t).replace(" €", "")}</text>`;
  const short = CAP_RANGES[capRange] <= 1, n = 6;
  const dOpts = spanDays > 1100 ? { year: "numeric" } : spanDays > 90 ? { month: "short", year: "2-digit" } : { day: "2-digit", month: "short" };
  for (let k = 0; k <= n; k++) {
    const i = Math.round(k * (pts.length - 1) / n), dt = new Date(pts[i].t);
    s += `<text x="${x(pts[i].t)}" y="${H - 6}" text-anchor="${k === 0 ? "start" : k === n ? "end" : "middle"}" font-size="11" fill="var(--muted)">${short ? dt.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" }) : dt.toLocaleDateString("es-ES", dOpts)}</text>`;
  }
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(vals[i]).toFixed(1)}`).join("");
  s += `<path d="${path}L${x(pts[pts.length - 1].t)},${H - P.b}L${P.l},${H - P.b}Z" fill="url(#capFill)"/>`;
  s += `<path d="${path}" fill="none" class="neon-line" stroke="var(--neon)" stroke-width="2" stroke-linejoin="round"/>`;
  s += `<circle id="capDot" r="4" fill="var(--neon)" stroke="var(--surface)" stroke-width="2" visibility="hidden"/>`;
  s += `<line id="capXh" y1="${P.t}" y2="${H - P.b}" stroke="var(--muted)" visibility="hidden"/>`;
  s += `<rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="capHit"/></svg>`;
  el.innerHTML = s;
  el.dataset.trend = up ? "up" : "down";
  const svg = el.querySelector("svg"), tip = $("#tip"), hit = el.querySelector("#capHit");
  hit.addEventListener("mousemove", e => {
    const r = svg.getBoundingClientRect(), mx = (e.clientX - r.left) * (W / r.width);
    const tm = t0 + ((mx - P.l) / (W - P.l - P.r)) * (t1 - t0);
    let i = 0; while (i < pts.length - 1 && new Date(pts[i + 1].t).getTime() <= tm) i++;
    if (i < pts.length - 1 && tm - new Date(pts[i].t).getTime() > new Date(pts[i + 1].t).getTime() - tm) i++;
    const p = pts[i], cx = x(p.t), cy = y(vals[i]);
    el.querySelector("#capDot").setAttribute("cx", cx); el.querySelector("#capDot").setAttribute("cy", cy); el.querySelector("#capDot").setAttribute("visibility", "visible");
    const xh = el.querySelector("#capXh"); xh.setAttribute("x1", cx); xh.setAttribute("x2", cx); xh.setAttribute("visibility", "visible");
    const diff = 100 * (vals[i] - vals[0]) / vals[0];
    tip.hidden = false;
    tip.innerHTML = `<b>${String(Math.round(vals[i])).replace(/\B(?=(\d{3})+(?!\d))/g, THS())} ${capData.eur_rate ? "€" : "$"}</b><br>` +
      `${new Date(p.t).toLocaleString("es-ES", { day: "numeric", month: "short", year: "numeric", ...(short || CAP_RANGES[capRange] <= 7 ? { hour: "2-digit", minute: "2-digit" } : {}) })}<br>` +
      `<span class="${diff >= 0 ? "pos" : "neg"}">${diff >= 0 ? "+" : ""}${dec(diff, 2)}%</span> desde el inicio del rango${p.vol ? ` · vol. ${money(p.vol)}` : ""}`;
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (e.clientY - tip.offsetHeight - 10) + "px";
  });
  hit.addEventListener("mouseleave", () => { tip.hidden = true; ["#capDot", "#capXh"].forEach(q => el.querySelector(q).setAttribute("visibility", "hidden")); });
}
addEventListener("resize", () => { if (location.hash === "#noticias" && capData) { clearTimeout(drawCapChart._t); drawCapChart._t = setTimeout(renderMarketCap, 150); } });

showView();
refresh(); pollLive(); pollStatus(); pollProcessing();
setInterval(pollProcessing, 3000);
setInterval(pollLive, 2000);
setInterval(pollStatus, 4000);


// ---------- Actualizaciones (cs2stats/updater.py) ----------
let UPD = null;
const UPD_PHASE = { descargando: "Descargando", preparando: "Preparando", reiniciando: "Reiniciando la app" };
function updNotes(lt) {
  const n = Array.isArray(lt.notas) ? lt.notas : String(lt.notas || "").split("\n").filter(Boolean);
  return n.length ? `<ul class="upd-notes">${n.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
}
function updSize(lt) {
  const f = lt.kind === "instalador" ? lt.instalador : lt.codigo, b = f && f.size;
  return b ? (b > 2 ** 30 ? `${(b / 2 ** 30).toFixed(2)} GB` : `${Math.max(1, Math.round(b / 2 ** 20))} MB`) : "";
}
function updPageHTML(u) {
  if (!u) return `<div class="item">No se pudo leer el estado de las actualizaciones.</div>`;
  const cur = `<div class="item"><b>Versión instalada</b>CS2 STATS ${esc(u.current)}${u.installed ? "" : ` <small class="muted">(versión del proyecto: se actualiza con Git)</small>`}</div>`;
  if (!u.repo) return cur + `<div class="item"><b>Buscar actualizaciones</b>Todavía no están configuradas (falta el repositorio de GitHub donde se publican).</div>`;
  const when = u.checked_at ? date(u.checked_at) : "todavía no";
  let body;
  if (u.phase && u.phase !== "error") {
    body = `<div class="item"><b>${UPD_PHASE[u.phase] || "Actualizando"}…</b><div class="upd-bar"><i style="width:${Math.round((u.pct || 0) * 100)}%"></i></div>
      ${u.message ? `<div class="muted">${esc(u.message)}</div>` : ""}</div>`;
  } else if (u.latest) {
    const lt = u.latest, big = lt.kind === "instalador";
    body = `<div class="item upd-new"><b>Hay una versión nueva: ${esc(lt.version)}</b>
      <div class="muted">${lt.fecha ? esc(lt.fecha) + " · " : ""}${big ? "Actualización grande: se descarga el instalador completo" : "Actualización pequeña: solo cambia la app"}${updSize(lt) ? ` (${updSize(lt)})` : ""}.</div>
      ${updNotes(lt)}
      <div class="upd-actions"><button class="btn primary" id="updGo"${u.installed ? "" : " disabled"}>${big ? "Descargar e instalar" : "Actualizar ahora"}</button>
      <span class="muted">${u.installed ? "La app se cerrará y volverá a abrirse sola. Tus partidas y ajustes no se tocan." : "En la versión del proyecto se actualiza con Git."}</span></div>
      ${u.phase === "error" ? `<div class="bad">No se pudo actualizar: ${esc(u.message || "")}</div>` : ""}</div>`;
  } else {
    body = `<div class="item"><b>${u.error ? "No se pudo comprobar" : "Tienes la última versión ✓"}</b>${u.error ? `<span class="bad">${esc(u.error)}</span>` : ""}</div>`;
  }
  return cur + body + `<div class="item"><b>Buscar actualizaciones</b>Se comprueba sola al abrir la app y cada 6 horas; nunca se instala sin que lo pidas. Última comprobación: ${when}.
    <div style="margin-top:6px"><button class="btn" id="updCheck">Buscar ahora</button></div></div>`;
}
function setupUpdPage() {
  const c = $("#updCheck");
  if (c) c.onclick = async () => { c.disabled = true; c.textContent = "Buscando…"; UPD = await api("/api/update/check", { method: "POST" }); showUpdBanner(); openSettings(); };
  const g = $("#updGo");
  if (g) g.onclick = () => installUpdate();
  if (UPD && UPD.phase && UPD.phase !== "error") setTimeout(() => { if ($("#settings").open && settingsPage === "actualizaciones") openSettings(); }, 1500);
}
async function installUpdate() {
  const r = await fetch("/api/update/install", { method: "POST" }).then(x => x.json());
  if (r.error) { toast(r.error, 6000); return; }
  UPD = r; showUpdBanner(); pollUpdate();
}
async function pollUpdate() {
  try { UPD = await api("/api/update"); } catch { UPD = { ...(UPD || {}), phase: "reiniciando" }; }   // el servidor ya se cerró
  showUpdBanner();
  if ($("#settings").open && settingsPage === "actualizaciones") openSettings();
  if (UPD.phase && UPD.phase !== "error") setTimeout(pollUpdate, 1000);
}
function showUpdBanner() {
  let b = $("#updBanner");
  const u = UPD;
  if (!u || (!u.latest && !(u.phase && u.phase !== "error")) || sessionStorage.getItem("cs2fp.updHide") === (u.latest && u.latest.version) && !u.phase) { if (b) b.remove(); return; }
  if (!b) { b = document.createElement("div"); b.id = "updBanner"; b.setAttribute("role", "status"); document.body.appendChild(b); }
  if (u.phase && u.phase !== "error") {
    b.innerHTML = `<b>${UPD_PHASE[u.phase] || "Actualizando"}…</b><div class="upd-bar"><i style="width:${Math.round((u.pct || 0) * 100)}%"></i></div><small>${esc(u.message || "No cierres la app.")}</small>`;
    return;
  }
  b.innerHTML = `<b>Hay una versión nueva: ${esc(u.latest.version)}</b><small>Tienes la ${esc(u.current)}.</small>
    <div class="upd-actions"><button class="btn primary sm" id="updBView">Ver novedades</button><button class="btn ghost sm" id="updBLater">Más tarde</button></div>`;
  $("#updBView").onclick = () => { settingsPage = "actualizaciones"; openSettings(); };
  $("#updBLater").onclick = () => { sessionStorage.setItem("cs2fp.updHide", u.latest.version); b.remove(); };
}
async function loadUpdate() {
  try { UPD = await api("/api/update"); showUpdBanner(); } catch { /* sin servidor */ }
}
setTimeout(loadUpdate, 30000);         // el servidor busca a los 20 s de arrancar
setInterval(loadUpdate, 30 * 60000);

// Móvil con el PC apagado: static/sw.js guarda lo último que se vio. Solo en el servidor del móvil (app.py marca la
// página con data-movil) y por HTTPS, que es lo que exige el navegador. Si lo que se ve es la copia, se avisa arriba.
(() => {
  if (!document.documentElement.dataset.movil) return;
  if (!window.isSecureContext || !("serviceWorker" in navigator)) {
    // Sin candado no se puede guardar nada: se cuenta una vez cómo ponerlo (/certificado), hasta que se cierre
    if (window.isSecureContext || localStorage.getItem("cs2m.certhint")) return;
    const hint = document.createElement("div");
    hint.className = "offline-bar cert-bar"; hint.setAttribute("role", "status");
    hint.innerHTML = `<span>Ver tus datos con el PC apagado</span><a class="btn sm" href="/certificado">Cómo</a>
      <button class="btn ghost sm" type="button" aria-label="Cerrar">×</button>`;
    hint.querySelector("button").onclick = () => { localStorage.setItem("cs2m.certhint", "1"); hint.remove(); };
    document.body.appendChild(hint);
    return;
  }
  const first = !navigator.serviceWorker.controller;
  navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(reg => {
    if (!first) return;   // la primera vez se guarda también lo que ya se había cargado
    const icons = ["/static/favicon.png", "/static/manifest.json", "/static/icons/icon-192.png", "/static/icons/apple-touch-icon.png"];
    setTimeout(() => reg.active?.postMessage({ type: "warm", urls: ["/", ...icons, ...performance.getEntriesByType("resource").map(x => x.name)] }), 3000);
  }).catch(() => { });
  let bar = null, oldest = 0;
  const when = t => new Date(t).toLocaleString(I18N.lang === "en" ? "en-GB" : "es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  navigator.serviceWorker.addEventListener("message", e => {
    const m = e.data || {};
    if (m.type === "online") {
      if (bar && !bar.dataset.back) {
        bar.dataset.back = "1"; bar.classList.add("back");
        bar.innerHTML = `<b>Vuelve a haber conexión con el PC</b><button class="btn sm" type="button">Actualizar</button>`;
        bar.querySelector("button").onclick = () => location.reload();
      }
      return;
    }
    if (m.type !== "offline") return;
    if (m.saved) oldest = oldest ? Math.min(oldest, m.saved) : m.saved;
    if (!bar || bar.dataset.back) { bar?.remove(); bar = document.createElement("div"); bar.className = "offline-bar"; bar.setAttribute("role", "status"); document.body.appendChild(bar); }
    const sy = window.Movil && Movil.last();
    bar.innerHTML = `<b>Sin conexión con el PC</b><span>${sy ? `Sincronizado ${esc(Movil.ago(sy.at))}` : oldest ? `Datos guardados el ${esc(when(oldest))}` : "Esto aún no se había guardado en el móvil"}</span>`;
  });
})();
