// =====================================================================
// Lineups (pestaña Lineups)
// Granadas de demos de profesionales (carpeta demos\pro). Estructura parecida a csnades.gg:
// mapa -> radar con los puntos donde caen -> desde dónde se lanzan -> ficha con técnica, movimiento,
// precisión, tiempo en el aire y el comando de consola para practicarlo.
// =====================================================================
(() => {
  const KINDS = [["", "Todas"], ["smoke", "Humos"], ["molotov", "Molotovs"], ["flash", "Flashes"], ["he", "HE"]];
  const TEAMS = [["", "Todos"], ["T", "T"], ["CT", "CT"]];
  const SHOW = [["all", "Todos"], ["rec", "Recomendados"], ["fav", "Favoritos"]];
  const KIND_ES = { smoke: "Humo", molotov: "Molotov", flash: "Flash", he: "HE" };
  const KIND_COL = { smoke: "#cfd6e0", molotov: "#ff8a1f", flash: "#fff27a", he: "#ff5d4d" };
  const ICON = { smoke: "smokegrenade", molotov: "molotov", flash: "flashbang", he: "hegrenade" };
  const CLICK = { L: "clic izquierdo", R: "clic derecho", LR: "clic izquierdo + derecho" };
  const MOVE = { quieto: "Quieto", andando: "Andando", corriendo: "Corriendo" };
  const MAP_NAME = m => (m || "").replace(/^de_|^cs_/, "").replace(/^./, c => c.toUpperCase()).replace("Dust2", "Dust II").replace("Cbble", "Cobblestone");
  const OPT_KEY = "cs2fp.lineups";
  const fmt1 = v => Number(v).toLocaleString("es-ES", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const nf = v => Number(v).toLocaleString(window.NUMLOC || "es-ES");
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());

  const saved = (() => { try { return JSON.parse(localStorage.getItem(OPT_KEY)) || {}; } catch { return {}; } })();
  const S = { sum: null, map: saved.map || null, data: null, kind: saved.kind || "", team: saved.team || "", show: saved.show || "all",
              layer: "", target: null, sel: null, hover: null, visible: false, poll: null, wasBusy: false,
              job: null, jobPoll: null, shotV: Date.now(), wideView: false };
  const save = () => { try { localStorage.setItem(OPT_KEY, JSON.stringify({ map: S.map, kind: S.kind, team: S.team, show: S.show })); } catch { } };

  const technique = l => `${l.jump ? "Salto + " : ""}${l.jump ? CLICK[l.click] : CLICK[l.click][0].toUpperCase() + CLICK[l.click].slice(1)}`;
  const movement = l => MOVE[l.move] + (l.crouch ? " agachado" : "");
  const passes = l => (!S.kind || l.kind === S.kind) && (!S.team || l.team === S.team)
    && (S.show !== "rec" || l.rec) && (S.show !== "fav" || l.fav);
  const onLayer = lower => !S.data || S.data.layers.length < 2 || (lower ? "lower" : "") === S.layer;

  function seg(el, opts, cur, cb) {
    el.innerHTML = opts.map(([v, t]) => `<button data-v="${v}"${v === cur ? ' class="on"' : ""}>${t}</button>`).join("");
    el.onclick = e => { const b = e.target.closest("button"); if (!b) return; el.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); cb(b.dataset.v); };
  }

  // ------------------------------------------------------------ carga
  async function loadSummary() {
    S.sum = await api("/api/lineups");
    renderDemos();
    const st = S.sum.status;
    const busy = st.running || (S.sum.pending > 0 && S.sum.auto);
    clearTimeout(S.poll);
    if (busy && S.visible) S.poll = setTimeout(loadSummary, 3000);
    if (S.wasBusy && !busy) S.data = null;            // acabó de procesar: hay lineups nuevos
    S.wasBusy = busy;
    const maps = S.sum.maps.filter(m => m.lineups > 0);
    if (!maps.length) { S.map = null; renderEmpty(); return; }
    if (!maps.some(m => m.map === S.map)) S.map = maps[0].map;
    seg($("#luMaps"), maps.map(m => [m.map, `${MAP_NAME(m.map)} <small>${nf(m.lineups)}</small>`]), S.map, v => { S.map = v; save(); S.target = S.sel = null; loadMap(); });
    if (!S.data || S.data.map !== S.map) await loadMap();
  }

  async function loadMap() {
    $("#luMsg").hidden = true;
    S.data = await api(`/api/lineups/map/${S.map}`);
    if (S.data.error) { msg(`<div class="empty">${esc(S.data.error)}</div>`); return; }
    S.layer = "";
    const ly = $("#luLayer");
    ly.hidden = S.data.layers.length < 2;
    seg(ly, S.data.layers.map(l => [l, l ? "Piso inferior" : "Piso superior"]), S.layer, v => { S.layer = v; drawRadar(); });
    $("#luStage").hidden = false;
    $("#luRadar").innerHTML = `<img alt="" draggable="false"><svg viewBox="0 0 1024 1024" aria-label="Radar con los lineups"></svg>`;
    setRadarImg();
    $("#luLegend").innerHTML = Object.entries(KIND_ES).map(([k, t]) => `<span><i style="background:${KIND_COL[k]}"></i>${t}</span>`).join("");
    render();
    pollPack();
  }
  function setRadarImg() { const im = $("#luRadar img"); if (im) im.src = `/api/radar/${S.map}${S.layer ? "?layer=" + S.layer : ""}`; }

  function msg(html) { $("#luMsg").innerHTML = html; $("#luMsg").hidden = false; $("#luStage").hidden = true; }

  function renderEmpty() {
    $("#luMaps").innerHTML = "";
    const st = S.sum.status;
    const working = st.running ? `<p class="lu-working"><span class="lu-spin"></span>Procesando ${esc(st.current || "")} (${st.done + 1} de ${st.total})…</p>` : "";
    msg(`<div class="lu-empty">
      <h3>Todavía no hay lineups</h3>
      <p>Los lineups salen de <b>demos de partidos profesionales</b>: la app mira cada granada que lanzan y se queda con las que repiten
      desde el mismo sitio y con el mismo ángulo.</p>
      <ol>
        <li>Abre los resultados de HLTV y entra en un partido (mejor de los equipos top).</li>
        <li>Pulsa <b>GOTV Demo</b> y descarga el archivo (.rar).</li>
        <li>Muévelo a la carpeta <code>${esc(S.sum.folder)}</code>. La app lo descomprime y lo procesa sola.</li>
      </ol>
      <p class="muted">Con 2 o 3 partidos por mapa ya salen los lineups más usados; cuantos más, mejor.</p>
      <div class="lu-actions">
        <button class="btn primary" data-open="hltv">Abrir resultados de HLTV</button>
        <button class="btn" data-open="folder">Abrir la carpeta</button>
        <button class="btn ghost" data-act="scan">Procesar ahora</button>
      </div>${working}</div>`);
  }

  // ------------------------------------------------------------ dibujo
  function render() { drawRadar(); drawSide(); }

  function visibleTargets() {
    const L = S.data.lineups;
    return S.data.targets.map(t => ({ ...t, ls: t.lineups.map(i => L[i]).filter(passes) })).filter(t => t.ls.length);
  }

  function drawRadar() {
    const svg = $("#luRadar svg"); if (!svg || !S.data) return;
    setRadarImg();
    const L = S.data.lineups, targets = visibleTargets();
    let h = "";
    const path = l => `M${l.traj.map(p => p.join(",")).join("L")}`;
    // Trayectorias: las del destino elegido (o en el que está el ratón)
    const focusT = S.sel != null ? L[S.sel].target : S.target != null ? S.target : S.hover;
    if (focusT != null) {
      const tg = targets.find(t => t.id === focusT);
      for (const l of tg ? tg.ls : []) {
        const on = S.sel === l.id;
        h += `<path class="lu-traj${on ? " on" : ""}" d="${path(l)}" style="--c:${KIND_COL[l.kind]}"/>`;
      }
      for (const l of tg ? tg.ls : []) {
        if (!onLayer(l.lower)) continue;
        const [x, y] = l.start, on = S.sel === l.id;
        h += `<g class="lu-origin${on ? " on" : ""}" data-l="${l.id}" transform="translate(${x},${y})">
          <circle r="${on ? 11 : 8}" class="${l.team === "T" ? "t" : l.team === "CT" ? "ct" : ""}"/>
          ${l.jump ? `<text y="4">J</text>` : ""}<title>${esc(l.name)} · ${esc(technique(l))}</title></g>`;
      }
    }
    for (const t of targets) {
      if (!onLayer(t.lower)) continue;
      const dim = focusT != null && focusT !== t.id;
      const rec = t.ls.some(l => l.rec);
      h += `<g class="lu-pin${dim ? " dim" : ""}${focusT === t.id ? " on" : ""}${rec ? " rec" : ""}" data-t="${t.id}" transform="translate(${t.x},${t.y})" style="--c:${KIND_COL[t.kind]}">
        <circle r="15"/><image href="/api/weapon-icon/${ICON[t.kind]}" x="-10" y="-10" width="20" height="20"/>
        ${t.ls.length > 1 ? `<text class="cnt" x="13" y="-10">${t.ls.length}</text>` : ""}
        <title>${KIND_ES[t.kind]} a ${esc(t.place || "zona sin nombre")} · ${t.ls.length} ${t.ls.length > 1 ? "posiciones" : "posición"}</title></g>`;
    }
    svg.innerHTML = h;
  }

  function card(l) {
    return `<button class="lu-item${S.sel === l.id ? " on" : ""}" data-l="${l.id}">
      <img src="/api/weapon-icon/${ICON[l.kind]}" alt="">
      <span class="lu-item-t"><b>${esc(l.name)}</b><small>${esc(technique(l))} · ${esc(movement(l))} · ${nf(l.n)}×</small></span>
      <span class="lu-item-r">${l.fav ? '<i class="lu-star on">★</i>' : ""}${l.rec ? '<i class="lu-rec" title="Recomendado: de los que más repiten los profesionales">REC</i>' : ""}
      <span class="lu-side-tag ${l.team === "T" ? "t" : "ct"}">${l.team || "?"}</span></span></button>`;
  }

  function drawSide() {
    const side = $("#luSide"), L = S.data.lineups;
    if (S.sel != null) { side.innerHTML = ficha(L[S.sel]); return; }
    let list, head;
    if (S.target != null) {
      const tg = visibleTargets().find(t => t.id === S.target);
      if (!tg) { S.target = null; return drawSide(); }
      list = tg.ls;
      head = `<div class="lu-head"><button class="btn ghost sm" data-act="back">← Todos</button>
        <h3>${KIND_ES[tg.kind]} a ${esc(tg.place || "zona sin nombre")}</h3><small>${list.length} ${list.length > 1 ? "posiciones desde las que se lanza" : "posición"}</small></div>`;
    } else {
      list = L.filter(passes);
      const th = S.data.throws;
      head = `<div class="lu-head"><h3>${nf(list.length)} lineups en ${MAP_NAME(S.map)}</h3>
        <small>de ${nf(th)} granadas de profesionales · pulsa un punto del radar o un lineup</small></div>${shotsBar()}`;
    }
    side.innerHTML = head + (list.length ? `<div class="lu-list">${list.map(card).join("")}</div>`
      : `<div class="empty">${S.show === "fav" ? "Aún no tienes favoritos en este mapa: márcalos con ★ en la ficha." : "Ningún lineup con estos filtros."}</div>`);
  }

  function ficha(l) {
    const L = S.data.lineups, tg = S.data.targets[l.target];
    const sim = tg.lineups.filter(i => i !== l.id).map(i => L[i]).filter(passes);
    const rate = l.total > l.n ? ` · cae aquí ${l.n} de ${l.total} veces` : "";
    const chip = (lab, val, cls = "") => `<div class="lu-chip ${cls}"><small>${lab}</small><b>${val}</b></div>`;
    return `<div class="lu-head"><button class="btn ghost sm" data-act="back">← Volver</button></div>
      <div class="lu-ficha">
        <div class="lu-title"><img src="/api/weapon-icon/${ICON[l.kind]}" alt=""><div><h3>${esc(l.name)}</h3>
          <small>${esc(MAP_NAME(S.map))} · ${KIND_ES[l.kind]}${l.rec ? " · <b class='lu-rec'>Recomendado</b>" : ""}</small></div></div>
        ${shotBox(l)}
        <div class="lu-chips">
          ${chip("Equipo", l.team === "T" ? "Terrorista" : l.team === "CT" ? "Antiterrorista" : "—", l.team === "T" ? "t" : "ct")}
          ${chip("Técnica", esc(technique(l)))}
          ${chip("Movimiento", esc(movement(l)))}
          ${chip("Precisión", l.precision || "—")}
          ${chip("Tiempo en el aire", fmt1(l.air) + " s")}
        </div>
        <p class="lu-seen">Visto <b>${nf(l.n)}</b> ${l.n > 1 ? "veces" : "vez"} · ${l.players} ${l.players > 1 ? "jugadores" : "jugador"} · ${l.demos} ${l.demos > 1 ? "demos" : "demo"}${rate}</p>
        ${l.names.length ? `<p class="lu-names">Lo usan: ${l.names.map(esc).join(", ")}</p>` : ""}
        <div class="lu-how">
          <p><b>Desde:</b> ${esc(l.from || "—")} · <b>Cae en:</b> ${esc(l.to || "—")}</p>
          <p class="muted">Para practicarlo: crea una partida local con <code>sv_cheats 1</code>, pega el comando en la consola y lanza con la técnica indicada.</p>
        </div>
        <div class="lu-console"><code>${esc(l.console)}</code></div>
        <div class="lu-actions">
          <button class="btn primary" data-act="copy">Copiar consola</button>
          <button class="btn${l.fav ? " on" : ""}" data-act="fav">${l.fav ? "★ En favoritos" : "☆ Añadir a favoritos"}</button>
          <button class="btn ghost" data-act="csnades" title="Abre csnades.gg en Chrome para ver vídeos de lineups de este mapa">Ver en csnades.gg</button>
        </div>
        ${l.precision ? "" : `<p class="muted small">La precisión se calcula cuando se ha visto 3 veces o más.</p>`}
        ${sim.length ? `<h4>Parecidos (caen en el mismo sitio)</h4><div class="lu-list">${sim.map(card).join("")}</div>` : ""}
      </div>`;
  }

  // ------------------------------------------------------------ capturas en CS2
  const jobRunning = () => S.job && S.job.state === "running";
  function jobLine() {
    const j = S.job; if (!j) return "";
    if (j.state === "running") return `<p class="lu-working"><span class="lu-spin"></span>${esc(j.step || "")} · ${nf(j.done || 0)} de ${nf(j.n)} hechas
      <button class="btn ghost sm" data-act="shotsCancel">Cancelar</button></p>`;
    if (j.state === "error") return `<p class="bad">Capturas: ${esc(j.error || j.step)}</p>`;
    if (j.state === "done") return `<p class="muted small">Capturas hechas: ${nf(j.done || 0)} en ${nf(j.seconds || 0)} s.</p>`;
    return "";
  }
  // miniaturas que faltan (lineups nuevos) o desfasadas (las demos nuevas movieron el lineup) en todos los mapas
  const todoAll = () => S.sum ? S.sum.maps.reduce((a, m) => a + (m.shots_todo || 0), 0) : 0;
  const todoMaps = () => S.sum ? S.sum.maps.filter(m => m.shots_todo > 0).length : 0;
  function allBtn(cls = "btn sm") {
    const n = todoAll();
    if (jobRunning()) return "";
    if (!n) return `<button class="${cls}" disabled title="Cuando añadas demos y salgan lineups nuevos (o se muevan los que ya hay), este botón hará sus fotos en CS2">Crear las miniaturas nuevas · todas hechas</button>`;
    return `<button class="${cls}" data-act="shotsAll" title="Abre CS2 una sola vez, recorre los mapas y fotografía los lineups sin miniatura o desfasados (unos 3,5 s por lineup). Al acabar cierra CS2 y OBS.">Crear las miniaturas nuevas (${nf(n)}${todoMaps() > 1 ? ` en ${todoMaps()} mapas` : ""})</button>`;
  }
  function shotsBar() {
    const L = S.data.lineups, have = S.data.shots || 0, miss = S.data.todo ?? L.length - have;
    const old = L.filter(l => l.shot_old).length;
    const mapBtn = miss && !jobRunning() ? `<button class="btn sm" data-act="shotsMap" title="Abre CS2 en modo herramientas con el mapa en local, se coloca en cada lineup y hace las fotos con OBS (unos 3,5 s por lineup). Al acabar cierra CS2.">${miss > 1 ? `Hacer las ${nf(miss)} de este mapa` : "Hacer la de este mapa"}</button>` : "";
    return `<div class="lu-shotsbar"><span>Capturas en CS2: <b>${nf(have)}</b> de ${nf(L.length)}${old ? ` · ${nf(old)} desfasada${old > 1 ? "s" : ""}` : ""}</span>
      ${packLine() || mapBtn + allBtn(miss ? "btn ghost sm" : "btn sm")}
      ${jobLine()}</div>`;
  }
  // Capturas que se descargan por mapa: mientras bajan se avisa y se vuelve a pedir el mapa hasta que acaben
  const packBusy = () => S.data && S.data.pack && S.data.pack.state === "running";
  function packLine() {
    const p = S.data && S.data.pack;
    if (!p) return "";
    if (p.state === "running") return `<span class="lu-pack">Descargando las capturas de este mapa… <b>${p.pct || 0} %</b>${p.size ? ` de ${nf(Math.round(p.size / 1048576))} MB` : ""}</span>`;
    if (p.state === "error") return `<span class="lu-pack bad" title="${esc(p.error || "")}">No se pudieron descargar las capturas de este mapa: se reintentará al volver a abrirlo.</span>`;
    return "";
  }
  async function pollPack() {
    clearTimeout(S.packPoll);
    if (!packBusy() || !S.visible) return;
    S.packPoll = setTimeout(async () => {
      const mp = S.map, d = await api(`/api/lineups/map/${mp}`);
      if (d.error || d.map !== S.map) return;
      const was = S.data.pack;
      S.data = d;
      if (d.pack && d.pack.state !== "running") { S.shotV = Date.now(); render(); }
      else { const bar = $(".lu-pack"); if (bar) bar.outerHTML = packLine(); else render(); }
      if (was) pollPack();
    }, 1500);
  }
  function shotBox(l) {
    const v = S.wideView && l.shot ? "wide" : "zoom";
    if (!l.shot && packBusy()) return `<div class="lu-shot empty"><p>${packLine()}</p></div>`;
    if (!l.shot) return `<div class="lu-shot empty"><p>Sin captura del juego todavía.</p>
      ${jobRunning() ? jobLine() : `<button class="btn sm" data-act="shotOne" title="Abre CS2 en modo herramientas, se coloca en este lineup y lo fotografía con OBS">Capturar en CS2</button>`}</div>`;
    const src = `/api/lineups/shot/${S.map}/${l.sid}/${v}?v=${S.shotV}`;
    const old = l.shot_old ? `<p class="lu-shot-old">Con las demos nuevas este lineup se ha movido un poco: la captura es de la posición anterior.
      ${jobRunning() ? "" : `<button class="btn sm" data-act="shotOne">Actualizar captura</button>`}</p>` : "";
    return `${old}<figure class="lu-shot"><img src="${src}" alt="Dónde apuntar" data-act="shotBig">
      <figcaption><span class="seg sm"><button data-act="shotZoom" class="${v === "zoom" ? "on" : ""}">Dónde apuntar</button><button data-act="shotWide" class="${v === "wide" ? "on" : ""}">Vista completa</button></span>
      <small>${v === "zoom" ? "Apunta al centro del círculo" : "El recuadro es la zona ampliada"}</small>
      ${jobRunning() || l.shot_old ? "" : `<button class="btn ghost sm" data-act="shotOne" title="Volver a hacer esta captura en CS2">Repetir</button>`}</figcaption></figure>`;
  }
  async function pollJob() {
    clearTimeout(S.jobPoll);
    const prev = S.job;
    S.job = await api("/api/lineups/shots/status");
    const changed = S.job && (!prev || prev.done !== S.job.done || prev.state !== S.job.state);
    const stateChanged = !prev || !S.job || prev.state !== S.job.state;
    const selShot = () => S.sel != null && S.data && S.data.lineups[S.sel] ? S.data.lineups[S.sel].shot : null;
    const before = selShot();
    if (changed && S.data && S.job.map === S.map) {
      const d = await api(`/api/lineups/map/${S.map}`);
      if (!d.error && d.map === S.map) { S.data = d; S.shotV = Date.now(); }
    }
    // con una ficha abierta solo se redibuja si cambia su captura o el estado del trabajo (no a cada foto)
    const redraw = S.sel == null ? changed || stateChanged : stateChanged || before !== selShot();
    if (stateChanged && S.job && S.job.state !== "running") {   // acabó: recuenta lo que falta en cada mapa
      const sum = await api("/api/lineups");
      if (sum && sum.maps) { S.sum = sum; renderDemos(); }
    }
    if ((redraw || (prev && !S.job)) && S.data && !S.data.error && $("#luRadar svg")) render();
    if (jobRunning() && S.visible) S.jobPoll = setTimeout(pollJob, 2000);
  }
  async function startShots(body) {
    const r = await post("/api/lineups/shots", body);
    if (r && r.error) { toast(r.error); return; }
    toast("Abriendo CS2 para hacer las capturas…");
    S.job = r; render(); pollJob();
  }
  function bigShot(src) {
    const d = document.createElement("div");
    d.className = "lu-lightbox"; d.innerHTML = `<img src="${src}" alt="">`;
    d.onclick = () => d.remove();
    document.body.appendChild(d);
  }

  // ------------------------------------------------------------ demos procesadas
  function renderDemos() {
    const s = S.sum, st = s.status;
    $("#luDemosTag").textContent = `${nf(s.files.length)} ${s.files.length === 1 ? "archivo" : "archivos"} · carpeta demos\\pro`;
    const rows = s.files.map(f => `<tr><td title="${esc(f.path)}">${esc(f.name)}</td><td>${esc([...new Set((f.maps || "").split(",").filter(Boolean))].map(MAP_NAME).join(", "))}</td>
      <td class="num">${nf(f.throws || 0)}</td><td>${f.status === "ok" ? "Procesada" : `<span class="bad" title="${esc(f.message)}">Error: ${esc(f.message)}</span>`}</td>
      <td>${esc((f.at || "").replace("T", " ").slice(0, 16))}</td><td><button class="btn ghost sm" data-forget="${esc(f.path)}" title="Quitar sus granadas de los lineups (el archivo no se borra)">Quitar</button></td></tr>`).join("");
    const working = st.running ? `<p class="lu-working"><span class="lu-spin"></span>Procesando ${esc(st.current || "")} (${Math.min(st.done + 1, st.total)} de ${st.total})…</p>`
      : s.pending ? `<p class="lu-working">${s.pending} ${s.pending > 1 ? "archivos nuevos esperando" : "archivo nuevo esperando"}${s.auto ? " (se procesan solos en unos segundos)" : ""}.</p>` : "";
    $("#luDemos").innerHTML = `<p class="muted">Deja aquí las demos de HLTV (el .rar tal cual o los .dem): <code>${esc(s.folder)}</code>. Se procesan solas; no hace falta abrir CS2.</p>
      ${working}${st.running ? "" : `<p class="lu-working">${todoAll() ? `${nf(todoAll())} lineup${todoAll() > 1 ? "s" : ""} sin miniatura de CS2 (nuevos o desfasados).` : "Miniaturas de CS2: todas hechas."} ${allBtn()}</p>`}${st.last_error ? `<p class="bad">Último error: ${esc(st.last_error)}</p>` : ""}
      <div class="lu-actions"><button class="btn" data-open="hltv">Abrir resultados de HLTV</button><button class="btn" data-open="folder">Abrir la carpeta</button>
      <button class="btn ghost" data-act="scan">Procesar ahora</button></div>
      ${s.files.length ? `<div class="table-wrap"><table class="lu-table"><thead><tr><th>Archivo</th><th>Mapas</th><th class="num">Granadas</th><th>Estado</th><th>Fecha</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}`;
  }

  // ------------------------------------------------------------ eventos
  async function act(a) {
    const l = S.sel != null ? S.data.lineups[S.sel] : null;
    if (a === "back") { if (S.sel != null) S.sel = null; else S.target = null; render(); }
    else if (a === "copy" && l) { try { await navigator.clipboard.writeText(l.console); toast("Comando copiado: pégalo en la consola de CS2 (con sv_cheats 1)"); } catch { toast("No se pudo copiar"); } }
    else if (a === "fav" && l) { l.fav = !l.fav; await post("/api/lineups/fav", { key: l.key, on: l.fav }); render(); }
    else if (a === "csnades" && l) { post("/api/lineups/open", { what: "csnades", map: S.map, kind: l.kind }); toast("Abriendo csnades.gg en Chrome…"); }
    else if (a === "shotsMap") startShots({ map: S.map });
    else if (a === "shotsAll") startShots({ all: true });
    else if (a === "shotOne" && l) startShots({ map: S.map, key: l.key });
    else if (a === "shotsCancel") { await post("/api/lineups/shots/cancel"); pollJob(); }
    else if (a === "shotZoom" || a === "shotWide") { S.wideView = a === "shotWide"; drawSide(); }
    else if (a === "shotBig") { const im = $("#luSide .lu-shot img"); if (im) bigShot(im.src); }
    else if (a === "scan") { await post("/api/lineups/scan"); toast("Buscando demos nuevas en demos\\pro…"); setTimeout(loadSummary, 800); }
  }

  function bind() {
    seg($("#luKind"), KINDS, S.kind, v => { S.kind = v; save(); S.sel = null; render(); });
    seg($("#luTeam"), TEAMS, S.team, v => { S.team = v; save(); S.sel = null; render(); });
    seg($("#luShow"), SHOW, S.show, v => { S.show = v; save(); S.sel = null; render(); });
    $("#viewLineups").addEventListener("click", async e => {
      const o = e.target.closest("[data-open]");
      if (o) { post("/api/lineups/open", { what: o.dataset.open }); if (o.dataset.open === "hltv") toast("Abriendo HLTV en Chrome…"); return; }
      const f = e.target.closest("[data-forget]");
      if (f) { await post("/api/lineups/forget", { path: f.dataset.forget }); S.data = null; loadSummary(); return; }
      const b = e.target.closest("[data-act]"); if (b) { act(b.dataset.act); return; }
      const it = e.target.closest("[data-l]");
      if (it) { const l = S.data.lineups[+it.dataset.l]; S.sel = l.id; S.target = l.target; if (S.data.layers.length > 1) S.layer = l.lower ? "lower" : ""; render(); return; }
      const pin = e.target.closest("[data-t]");
      if (pin) { const id = +pin.dataset.t; S.sel = null; S.target = S.target === id ? null : id; render(); return; }
      if (e.target.closest("#luRadar")) { S.sel = null; S.target = null; render(); }
    });
    const radar = $("#luRadar");
    radar.addEventListener("mouseover", e => { const p = e.target.closest("[data-t]"); const id = p ? +p.dataset.t : null; if (id !== S.hover) { S.hover = id; if (S.target == null && S.sel == null) drawRadar(); } });
    radar.addEventListener("mouseleave", () => { if (S.hover != null) { S.hover = null; if (S.target == null && S.sel == null) drawRadar(); } });
    document.addEventListener("keydown", e => { if (S.visible && e.key === "Escape" && (S.sel != null || S.target != null) && !document.querySelector("dialog[open]")) act("back"); });
  }

  let inited = false;
  window.Lineups = {
    // Desde la pestaña Mapas: abrir directamente un mapa
    open(map) {
      if (map) { S.map = map; S.target = S.sel = null; save(); }
      if (location.hash === "#lineups") loadSummary(); else location.hash = "#lineups";
    },
    visible(v) {
      S.visible = v;
      if (!v) { clearTimeout(S.poll); return; }
      if (!inited) { inited = true; bind(); }
      loadSummary();
      pollJob();
    },
  };
  // app.js muestra la vista antes de que cargue este archivo: al abrir la app ya en #lineups
  if (location.hash === "#lineups") window.Lineups.visible(true);
})();
