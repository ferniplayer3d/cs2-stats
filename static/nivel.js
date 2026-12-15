"use strict";
// =====================================================================
// Análisis por nivel: tu nivel frente a cada rango (hexágono), tiempo hasta la baja y mira,
// zonas de impacto (muñeco), rendimiento según la ventaja y rol por mapa.
// Usa las utilidades de app.js y analysis.js ($, api, esc, qs, MAPS, dec, shortDate, toast…).
// =====================================================================
let lvlData = null, lvlBand = null;

const lvlFmt = (m, v) => v == null ? "—" : dec(v, m.dec) + (m.suf || "");
// ¿Mejor, peor o parecido? (menos del 4 % de diferencia = parecido)
function lvlCmp(m, a, b) {
  if (a == null || b == null) return "";
  const rel = Math.abs(a - b) / (Math.abs(b) || 1);
  if (rel < 0.04) return "";
  return (a > b) === m.higher ? "up" : "down";
}

async function loadLevel() {
  try { lvlData = await api("/api/analysis/level?" + qs() + (lvlBand != null ? "&band=" + lvlBand : "")); }
  catch {
    ["#anLevel", "#anAim", "#anHits"].forEach(s => $(s).innerHTML = `<div class="empty">No se pudo calcular.</div>`);
    return;
  }
  lvlBand = lvlData.band;
  renderLevel(); renderAimPanel(); renderHits();
}

// ---------------------------------------------------------------- 1. Tu nivel frente a cada rango
function renderLevel() {
  const d = lvlData, box = $("#anLevel");
  if (!d.matches) {
    box.innerHTML = `<div class="empty">Necesitas partidas con demo para comparar tu juego con el de cada rango.</div>`;
    $("#anLvlTag").textContent = "sin demos"; return;
  }
  const band = d.bands.find(b => b.id === d.band);
  $("#anLvlTag").textContent = `${d.matches} ${d.matches === 1 ? "partida tuya" : "partidas tuyas"} · ${d.rated} jugadores con Premier de referencia`;
  const rows = d.metrics.map(m => {
    const a = d.me[m.key], b = d.sel[m.key], c = lvlCmp(m, a, b);
    const diff = a != null && b != null ? a - b : null;
    return `<tr><td>${esc(m.label)}</td><td class="n"><b class="${c}">${lvlFmt(m, a)}</b></td><td class="n">${lvlFmt(m, b)}</td>
      <td class="n ${c}">${diff == null ? "—" : sgn(diff, m.dec) + (m.suf || "")}</td></tr>`;
  }).join("");
  box.innerHTML = `
    <div class="lvl-bar">
      <span class="muted">Rango:</span>
      <div class="seg sm lvl-seg" id="lvlSeg" role="group" aria-label="Rango con el que comparar">${d.bands.map(b =>
        `<button data-b="${b.id}"${b.id === d.band ? ' class="on"' : ""} title="${b.estimated ? `Estimado: solo ${b.n} jugadores medidos en tus partidas` : `${b.n} jugadores medidos en tus partidas`}"><i class="lvl-dot" style="background:${b.color}"></i>${esc(b.name)}${b.id === d.my_band ? " ★" : ""}</button>`).join("")}</div>
    </div>
    <p class="aim-note lvl-src">${band.estimated
      ? `⚠ En tus partidas solo hay ${band.n} ${band.n === 1 ? "jugador" : "jugadores"} de ${esc(band.name)}: sus valores son una <b>estimación</b> con la tendencia del resto de rangos.`
      : `${band.n} jugadores de ${esc(band.name)} medidos en tus demos.`}${d.my_premier ? ` Tu Premier: <b>${thou(d.my_premier)}</b> (★).` : ""}</p>
    <div class="table-wrap"><table class="lvl-t"><thead><tr><th>Estadística</th><th class="n">Tú</th><th class="n"><i class="lvl-dot" style="background:${band.color}"></i>${esc(band.name)}${band.estimated ? " <small class='muted'>(estimado)</small>" : ""}</th><th class="n">Diferencia</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div class="lvl-hex-wrap">
      <div class="lvl-hex">${hexSvg(d.hexagon, band.color)}</div>
      <div class="lvl-hex-side">
        <div class="lvl-legend"><span><i class="lvl-sw me"></i>Tú</span><span><i class="lvl-sw" style="background:${band.color}"></i>Media de ${esc(band.name)}</span></div>
        ${d.hexagon.map(h => `<div class="lvl-trait"><b>${esc(h.label)}</b><span class="muted">${HEX_HELP[h.key] || ""}</span>
          <div class="lvl-trait-v"><span class="${h.me != null && h.band != null ? (h.me >= h.band + 5 ? "up" : h.me <= h.band - 5 ? "down" : "") : ""}">Tú ${h.me ?? "—"}</span> · <span class="muted">rango ${h.band ?? "—"}</span></div></div>`).join("")}
      </div>
    </div>
    <p class="aim-note">Cada rasgo va de 0 a 100: qué parte de los ${d.pool} jugadores de referencia lo hace peor (50 = la media). La referencia son los otros jugadores de tus demos, con el Premier que tenían en esa partida. Rating, ADR y KAST dependen de los rivales (en cada rango juegas contra gente de tu nivel); la puntería, la mira y la utilidad son las que más cambian de un rango a otro.</p>`;
  $("#lvlSeg").onclick = e => {
    const b = e.target.closest("button"); if (!b || +b.dataset.b === lvlBand) return;
    lvlBand = +b.dataset.b; loadLevel();
  };
}
const HEX_HELP = {
  first_acc: "precisión de la primera bala de cada ráfaga",
  xhair: "grados entre tu mira y el rival cuando aparece (menos es mejor)",
  ttk: "tiempo desde tu primer impacto hasta la baja (menos es mejor)",
  ttd: "tiempo desde que aparece el rival hasta que le haces daño (menos es mejor)",
  hs_hits: "impactos que van a la cabeza",
  blind_r: "rivales cegados por ronda con tus flashes",
  adr: "daño medio por ronda",
};

function hexSvg(hex, bandColor) {
  const W = 340, C = W / 2, R = 128, n = hex.length;
  const pt = (i, v) => { const a = -Math.PI / 2 + i * 2 * Math.PI / n; return [C + Math.cos(a) * R * v / 100, C + Math.sin(a) * R * v / 100]; };
  const poly = vals => vals.map((v, i) => pt(i, v ?? 0).map(x => x.toFixed(1)).join(",")).join(" ");
  let g = "";
  [25, 50, 75, 100].forEach(r => { g += `<polygon points="${poly(hex.map(() => r))}" class="hx-ring${r === 50 ? " mid" : ""}"/>`; });
  hex.forEach((h, i) => {
    const [x, y] = pt(i, 100), [lx, ly] = pt(i, 112);
    g += `<line x1="${C}" y1="${C}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" class="hx-axis"/>`;
    const anchor = Math.abs(lx - C) < 8 ? "middle" : lx > C ? "start" : "end";
    g += `<text x="${lx.toFixed(1)}" y="${(ly + 4).toFixed(1)}" text-anchor="${anchor}" class="hx-lbl">${esc(h.label)}</text>`;
  });
  g += `<polygon points="${poly(hex.map(h => h.band))}" class="hx-band" style="fill:${bandColor};stroke:${bandColor}"/>`;
  g += `<polygon points="${poly(hex.map(h => h.me))}" class="hx-me"/>`;
  hex.forEach((h, i) => { if (h.me != null) { const [x, y] = pt(i, h.me); g += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.5" class="hx-dot"><title>${esc(h.label)}: ${h.me}</title></circle>`; } });
  return `<svg viewBox="-56 -6 ${W + 112} ${W + 12}" role="img" aria-label="Hexágono: tus rasgos frente a la media del rango">${g}</svg>`;
}

// ---------------------------------------------------------------- 2. Tiempo hasta la baja y mira
const AIM_CARDS = [
  { key: "ttd", title: "Tiempo hasta el daño", what: "Desde que el rival aparece (la demo lo marca como visto) hasta tu primer impacto. Media sin los extremos; los duelos de más de 1 s no cuentan.",
    tip: "Espera los asomos con la mira ya puesta en el ángulo y sin mirar a otro sitio: así solo tienes que disparar. Si tienes que girar 40° para apuntar, llegas tarde aunque tengas buenos reflejos." },
  { key: "xhair", title: "Posición de la mira", what: "Cuántos grados separaban tu mira del rival en el momento en que apareció (mediana).",
    tip: "Lleva la mira siempre a la altura de la cabeza y pegada a la esquina por donde puede salir el rival. Al asomarte, «corta» la esquina poco a poco: así solo tienes que hacer clic." },
  { key: "sacc", title: "Precisión con el rival a la vista", what: "Disparos que aciertan, contando solo los hechos con un rival a la vista (sin humos ni prefires, como Leetify).",
    tip: "Si es baja pero la primera bala va bien, el problema son las ráfagas largas o disparar en movimiento: para, tira 2-3 balas y vuelve a colocar." },
  { key: "first_acc", title: "Precisión de la primera bala", what: "Ráfagas cuya primera bala da a un rival.",
    tip: "La primera bala es la más precisa: no dispares hasta estar parado y con la mira encima. Mejor medio segundo tarde que una bala al aire." },
  { key: "still", title: "Disparos parado", what: "Balas de rifle disparadas con un rival a la vista y casi quieto: por debajo del 34 % de la velocidad del arma (counter-strafe, como Leetify).",
    tip: "Pulsa la tecla contraria a la que te mueves justo antes de disparar (A→D, D→A) para frenar en seco. Practícalo en un mapa de entrenamiento hasta que salga solo." },
  { key: "spray", title: "Control de la ráfaga", what: "Aciertos desde la 4.ª bala de cada ráfaga con armas automáticas (con un rival a la vista al empezarla).",
    tip: "Aprende el patrón de la AK y la M4 (mapas «recoil» del Workshop) o corta la ráfaga a las 4-5 balas y vuelve a empezar." },
  { key: "ttk", title: "Tiempo hasta la baja", what: "Desde tu primer impacto en un rival hasta que cae (sin contar las bajas de un solo disparo).",
    tip: "Para bajarlo: dispara parado y en ráfagas cortas, y apunta a la cabeza desde el primer tiro. Si fallas la primera bala, no sigas disparando en carrera: recoloca y vuelve a disparar." },
  { key: "onetap", title: "Bajas de un disparo", what: "Bajas en las que el primer impacto ya mata.",
    tip: "Sube con la mira bien colocada y cabeza: con rifles, un tiro a la cabeza sin casco mata y con casco deja al rival casi sin vida." },
];
function renderAimPanel() {
  const d = lvlData, box = $("#anAim");
  if (!d.matches) { box.innerHTML = `<div class="empty">Necesitas partidas con demo para medir tu puntería.</div>`; return; }
  const band = d.bands.find(b => b.id === d.band), nx = d.next;
  const M = Object.fromEntries(d.metrics.map(m => [m.key, m]));
  $("#anAimTag").textContent = `frente a ${band.name}${nx ? ` · objetivo: ${nx.name}` : ""}`;
  const cards = AIM_CARDS.map(c => {
    const m = M[c.key], me = d.me[c.key], b = d.sel[c.key];
    // Recomendado: la media del rango siguiente (o la del elegido si ya es el más alto), y nunca peor que la tuya
    let rec = nx ? nx.stats[c.key] : b;
    const ok = me != null && rec != null && (m.higher ? me >= rec : me <= rec);
    const cls = lvlCmp(m, me, b);
    return `<div class="aim-card">
      <div class="aim-card-h"><b>${esc(c.title)}</b>${ok ? `<span class="chip imp">✓ en el objetivo</span>` : ""}</div>
      <div class="aim-card-v"><span class="big ${cls}">${lvlFmt(m, me)}</span><span class="muted">tú</span></div>
      <div class="aim-card-cmp">
        <span><i class="lvl-dot" style="background:${band.color}"></i>${esc(band.name)}: <b>${lvlFmt(m, b)}</b></span>
        <span>Recomendado${nx ? ` para ${esc(nx.name)}` : ""}: <b>${lvlFmt(m, rec)}</b>${nx && nx.estimated ? " <small class='muted'>(estimado)</small>" : ""}</span>
      </div>
      <p class="muted aim-card-what">${esc(c.what)}</p>
      <p class="aim-card-tip">${esc(c.tip)}</p>
    </div>`;
  }).join("");
  const tr = d.aim_trend || [];
  box.innerHTML = `<div class="aim-cards">${cards}</div>
    ${tr.length >= 3 ? `<h3 class="sess-h">Partida a partida</h3><div class="aim-trends">
      ${trendSvg(tr, "ttd", "Tiempo hasta el daño (ms)", d.sel.ttd, false, band.color)}
      ${trendSvg(tr, "xhair", "Posición de la mira (°)", d.sel.xhair, false, band.color)}
      ${trendSvg(tr, "sacc", "Precisión con el rival a la vista (%)", d.sel.sacc, true, band.color)}
      ${trendSvg(tr, "still", "Disparos parado (%)", d.sel.still, true, band.color)}</div>` : ""}
    <p class="aim-note">Medido en tus demos: todos los duelos con armas de fuego (no cuchillo ni granadas). El valor recomendado es la media de los jugadores del rango siguiente al elegido; si ya estás en el más alto, la del propio rango. Cambia el rango arriba, en «Tu nivel frente a cada rango».</p>`;
}
function trendSvg(rows, key, title, ref, higher, refColor) {
  const pts = rows.map((r, i) => [i, r[key]]).filter(p => p[1] != null);
  if (pts.length < 3) return "";
  const W = 460, H = 150, P = { l: 40, r: 10, t: 14, b: 22 };
  const vals = pts.map(p => p[1]).concat(ref != null ? [ref] : []);
  let lo = Math.min(...vals), hi = Math.max(...vals); if (hi - lo < 1e-6) { hi += 1; lo -= 1; }
  const pad = (hi - lo) * 0.1; lo -= pad; hi += pad;
  const x = i => P.l + (W - P.l - P.r) * i / Math.max(1, rows.length - 1), y = v => P.t + (H - P.t - P.b) * (1 - (v - lo) / (hi - lo));
  let g = "";
  [lo + (hi - lo) * 0.1, (lo + hi) / 2, hi - (hi - lo) * 0.1].forEach(v => { g += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" class="tr-grid"/><text x="${P.l - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end" class="tr-lbl">${dec(v, key === "ttk" ? 0 : 1)}</text>`; });
  if (ref != null) g += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(ref).toFixed(1)}" y2="${y(ref).toFixed(1)}" class="tr-ref" style="stroke:${refColor}"><title>Media del rango: ${dec(ref, key === "ttk" ? 0 : 1)}</title></line>`;
  g += `<polyline points="${pts.map(([i, v]) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}" class="tr-line"/>`;
  pts.forEach(([i, v]) => { g += `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="3" class="tr-dot"><title>${esc(MAPS(rows[i].map))} · ${shortDate(rows[i].played_at)}: ${dec(v, key === "ttk" ? 0 : 1)}</title></circle>`; });
  return `<figure class="tr-fig"><figcaption>${esc(title)} <span class="muted">· línea de color: media del rango</span></figcaption><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title)}">${g}</svg></figure>`;
}

// ---------------------------------------------------------------- 3. Zonas de impacto (muñeco)
const ZONES = [["head", "Cabeza"], ["chest", "Pecho y cuello"], ["stomach", "Estómago"], ["arms", "Brazos"], ["legs", "Piernas"]];
function renderHits() {
  const d = lvlData, box = $("#anHits");
  const me = d.me.groups, band = d.bands.find(b => b.id === d.band), bg = d.sel.groups;
  if (!me) { box.innerHTML = `<div class="empty">Necesitas partidas con demo para ver dónde impactan tus disparos.</div>`; return; }
  $("#anHitTag").textContent = `tus impactos frente a ${band.name}`;
  const max = Math.max(...ZONES.map(([k]) => Math.max(me[k] || 0, (bg || {})[k] || 0)), 1);
  const tips = [];
  if (bg && me.head < bg.head - 2) tips.push(`Solo el ${dec(me.head, 1)} % de tus impactos van a la cabeza (${band.name}: ${dec(bg.head, 1)} %): sube la mira a la altura de la cabeza al moverte por el mapa.`);
  if (bg && (me.legs || 0) + (me.stomach || 0) > (bg.legs || 0) + (bg.stomach || 0) + 3) tips.push("Muchos impactos bajos (estómago y piernas): llevas la mira demasiado baja o el retroceso te tira hacia abajo al compensar de más.");
  if (bg && (me.arms || 0) > (bg.arms || 0) + 3) tips.push("Bastantes impactos en los brazos: suele pasar disparando a rivales de lado o tras una esquina; espera a ver el cuerpo entero o apunta al centro de la cabeza.");
  if (!tips.length) tips.push(`Tu reparto es parecido al de ${band.name}.`);
  box.innerHTML = `
    <div class="gr-tips">${tips.map(t => `<div class="gr-tip">${esc(t)}</div>`).join("")}</div>
    <div class="hb-wrap">
      ${dummySvg(me, max, "Tú", "var(--neon)")}
      ${bg ? dummySvg(bg, max, band.name + (band.estimated ? " (estimado)" : ""), band.color) : ""}
      <div class="table-wrap hb-table"><table><thead><tr><th>Zona</th><th class="n">Tú</th><th class="n">${esc(band.name)}</th></tr></thead><tbody>
        ${ZONES.map(([k, l]) => `<tr><td>${l}</td><td class="n"><b>${dec(me[k] || 0, 1)} %</b></td><td class="n muted">${bg ? dec(bg[k] || 0, 1) + " %" : "—"}</td></tr>`).join("")}
      </tbody></table></div>
    </div>
    <p class="aim-note">Porcentaje de tus impactos con armas de fuego a rivales que va a cada zona del cuerpo (el cuello cuenta como pecho). Cuanto más intenso el color, más impactos.</p>`;
}
function dummySvg(g, max, title, color) {
  const op = k => (0.12 + 0.88 * (g[k] || 0) / max).toFixed(2);
  const part = (k, shape) => `<g class="hb-part" style="--hb:${color};--o:${op(k)}"><title>${ZONES.find(z => z[0] === k)[1]}: ${dec(g[k] || 0, 1)} %</title>${shape}</g>`;
  const lbl = (k, x, y, a = "start") => `<text x="${x}" y="${y}" text-anchor="${a}" class="hb-lbl">${dec(g[k] || 0, 0)} %</text>`;
  return `<figure class="hb-fig"><figcaption>${esc(title)}</figcaption>
    <svg viewBox="-14 0 228 300" role="img" aria-label="Zonas de impacto: ${esc(title)}">
      ${part("head", `<circle cx="100" cy="34" r="22"/>`)}
      ${part("chest", `<path d="M66 66 Q100 56 134 66 L138 128 L62 128 Z"/><rect x="92" y="54" width="16" height="12" rx="3"/>`)}
      ${part("stomach", `<path d="M62 132 L138 132 L134 176 L66 176 Z"/>`)}
      ${part("arms", `<path d="M60 68 L44 74 L30 150 L44 154 L62 96 Z"/><path d="M140 68 L156 74 L170 150 L156 154 L138 96 Z"/>`)}
      ${part("legs", `<path d="M68 180 L98 180 L94 288 L72 288 Z"/><path d="M102 180 L132 180 L128 288 L106 288 Z"/>`)}
      ${lbl("head", 128, 30)}${lbl("chest", 100, 104, "middle")}${lbl("stomach", 100, 160, "middle")}${lbl("arms", 176, 118)}${lbl("legs", 140, 240)}
    </svg></figure>`;
}

// ---------------------------------------------------------------- 4. Rendimiento según la ventaja
let advData = null, advList = "thrown";
async function loadAdvantage() {
  try { advData = await api("/api/analysis/advantage?" + qs()); } catch { $("#anAdv").innerHTML = `<div class="empty">No se pudo calcular.</div>`; return; }
  renderAdvantage();
}
function renderAdvantage() {
  const d = advData, box = $("#anAdv");
  if (!d.rounds) { box.innerHTML = `<div class="empty">Necesitas partidas con demo para ver cómo te va con ventaja y en desventaja.</div>`; $("#anAdvTag").textContent = "sin demos"; return; }
  $("#anAdvTag").textContent = `${d.rounds} rondas en ${d.matches} ${d.matches === 1 ? "partida" : "partidas"}`;
  const cell = {}; d.grid.forEach(c => cell[c.me + "-" + c.them] = c);
  const kpi = (l, o, s) => `<div class="kpi"><div class="l">${l}</div><div class="v">${o && o.win != null ? dec(o.win, 0) + " %" : "—"}</div><div class="s">${s} · ${o ? o.n : 0} rondas</div></div>`;
  let grid = `<div class="adv-cap muted">Filas: vivos de tu equipo · columnas: rivales vivos</div>
    <div class="adv-grid" role="table" aria-label="Rondas ganadas según los jugadores vivos"><div class="adv-h" aria-hidden="true"></div>`;
  for (let t = 1; t <= 5; t++) grid += `<div class="adv-h" role="columnheader">${t}</div>`;
  for (let m = 5; m >= 1; m--) {
    grid += `<div class="adv-h" role="rowheader">${m}</div>`;
    for (let t = 1; t <= 5; t++) {
      const c = cell[m + "-" + t];
      const st = c && c.n >= 3 ? `style="--w:${(c.win / 100).toFixed(2)}"` : "";
      grid += `<div class="adv-c${m > t ? " adv" : m < t ? " dis" : ""}${c && c.n >= 3 ? "" : " few"}" ${st} title="${m} contra ${t}: ${c ? `${dec(c.win, 0)} % ganadas en ${c.n} rondas` : "sin rondas"}">
        ${c ? `<b>${c.n >= 3 ? dec(c.win, 0) + "%" : "·"}</b><small>${c.n}</small>` : ""}</div>`;
    }
  }
  grid += `</div>`;
  const list = advList === "thrown" ? d.thrown : d.comebacks;
  box.innerHTML = `
    <div class="kpis">
      ${kpi("Tras la primera baja de tu equipo", d.after_open.kill, "5 contra 4")}
      ${kpi("Tras la primera muerte de tu equipo", d.after_open.death, "4 contra 5")}
      ${kpi("Cuando la primera baja es tuya", d.my_open.kill, "abres tú")}
      ${kpi("Cuando eres la primera muerte", d.my_open.death, "te abren a ti")}
      <div class="kpi"><div class="l">Ventajas desaprovechadas</div><div class="v down">${d.thrown_n}</div><div class="s">rondas perdidas con 2 o más jugadores de ventaja</div></div>
      <div class="kpi"><div class="l">Remontadas</div><div class="v up">${d.comebacks_n}</div><div class="s">rondas ganadas tras ir 2 o más por detrás</div></div>
    </div>
    <div class="adv-wrap">
      <div><h3 class="sess-h">Rondas ganadas según los vivos</h3>${grid}
        <p class="aim-note">Cada casilla: rondas en las que en algún momento estuvisteis así y qué parte ganasteis (número pequeño: rondas). En morado, con ventaja; en gris, en desventaja.</p></div>
      <div><div class="seg sm" id="advSeg"><button data-l="thrown"${advList === "thrown" ? ' class="on"' : ""}>Ventajas desaprovechadas</button><button data-l="comebacks"${advList === "comebacks" ? ' class="on"' : ""}>Remontadas</button></div>
        <div class="adv-list">${list.length ? list.slice(0, 12).map(r => `<div class="adv-row"><span>${esc(MAPS(r.map))} · ronda ${r.round} <span class="side-${r.side}">${r.side}</span> <span class="muted">${shortDate(r.played_at)}</span></span>
          <span class="chip ${advList === "thrown" ? "" : "imp"}">${advList === "thrown" ? `perdida con +${r.adv}` : `ganada desde −${r.adv}`}</span>
          <button class="btn ghost sm adv-go" data-mid="${r.match_id}" data-r="${r.round}" title="Abrir esta ronda en la Replay">▶ Replay</button></div>`).join("")
          : `<div class="empty">${advList === "thrown" ? "Ninguna: no has perdido rondas con 2 o más de ventaja." : "Todavía ninguna remontada con 2 o más por detrás."}</div>`}</div></div>
    </div>`;
  $("#advSeg").onclick = e => { const b = e.target.closest("button"); if (b) { advList = b.dataset.l; renderAdvantage(); } };
  box.querySelectorAll(".adv-go").forEach(b => b.onclick = () => window.Replay && Replay.open(+b.dataset.mid, +b.dataset.r, { follow: true }));
}

// ---------------------------------------------------------------- 5. Rendimiento y rol por mapa
async function loadRoles() {
  let d;
  try { d = await api("/api/analysis/roles?" + qs()); } catch { $("#anRoles").innerHTML = `<div class="empty">No se pudo calcular.</div>`; return; }
  const box = $("#anRoles");
  if (!d.maps.length) { box.innerHTML = `<div class="empty">Aún no hay partidas con estos filtros.</div>`; return; }
  $("#anRoleTag").textContent = `${d.maps.length} mapas · rol según ${d.matches} ${d.matches === 1 ? "demo" : "demos"}`;
  const side = (s, r) => {
    if (!r || !r.role) return `<div class="role-side"><div class="role-h"><span class="side-${s}">${s}</span><span class="muted">${r ? `pocos datos (${r.rounds} rondas con demo)` : "sin demos en este lado"}</span></div></div>`;
    return `<div class="role-side"><div class="role-h"><span class="side-${s}">${s}</span><span class="role-chip role-${r.role}">${esc(r.name)}</span>${r.other.length ? `<small class="muted">también ${r.other.map(esc).join(", ").toLowerCase()}</small>` : ""}</div>
      <p class="role-desc">${esc(r.desc)}</p>
      <ul class="role-why">${r.why.map(w => `<li>${esc(w)}</li>`).join("")}</ul>
      <div class="role-f"><span>${dec(r.f.kpr, 2)} bajas por ronda</span>${r.f.open_win != null ? `<span>${dec(r.f.open_win, 0)} % de primeros duelos ganados</span>` : ""}${r.f.trades != null ? `<span>${dec(r.f.trades, 0)} % de tus bajas son tradeos</span>` : ""}<span>${r.rounds} rondas</span></div></div>`;
  };
  box.innerHTML = `<div class="role-grid">${d.maps.map(m => `<div class="role-card">
      <div class="role-top"><b>${esc(MAPS(m.map))}</b><span class="muted">${m.matches} ${m.matches === 1 ? "partida" : "partidas"}${m.demos ? ` · ${m.demos} con demo` : ""}</span></div>
      <div class="role-perf">
        <span><b class="${m.winrate == null ? "" : m.winrate >= 52 ? "up" : m.winrate <= 45 ? "down" : ""}">${m.winrate != null ? dec(m.winrate, 0) + " %" : "—"}</b> victorias</span>
        <span><b class="${m.rating == null ? "" : m.rating >= 1.1 ? "up" : m.rating < 0.95 ? "down" : ""}">${m.rating != null ? dec(m.rating, 2) : "—"}</b> rating</span>
        <span><b>${m.kd != null ? dec(m.kd, 2) : "—"}</b> K/D</span>
        <span><b>${m.adr != null ? dec(m.adr, 0) : "—"}</b> ADR</span>
      </div>
      ${side("T", m.T)}${side("CT", m.CT)}
    </div>`).join("")}</div>
    <p class="aim-note">El rendimiento cuenta todas tus partidas del mapa (también las de csstats); el rol solo sale de las partidas con demo y necesita al menos 12 rondas en ese lado. Se compara contigo mismo frente a tus compañeros de esas rondas: quién abre las rondas, quién lanza más flashes, quién juega más lejos del equipo y quién lleva el AWP.</p>`;
}

// Si la app se abre directamente en Análisis, analysis.js ya pidió los datos antes de cargar este archivo
if (location.hash === "#analisis") { loadLevel(); loadAdvantage(); loadRoles(); }
