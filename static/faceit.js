// Pestaña FACEIT: conectar con la API oficial (clave del usuario), perfil con nivel y ELO, tus números en FACEIT,
// FACEIT frente a Premier, mapas, evolución del ELO y últimas partidas. Datos de cs2stats/faceit.py.
(() => {
  let data = null, pollT = 0;
  const n = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" });
  const mapName = m => (m || "?").replace(/^(de|cs|ar)_/, "").replace(/^./, c => c.toUpperCase());
  const lvCls = l => "fcl" + (!l ? 0 : l >= 10 ? 10 : l >= 8 ? 8 : l >= 4 ? 4 : l >= 2 ? 2 : 1);
  const lvBadge = (l, big) => `<span class="fc-lv ${lvCls(l)}${big ? " big" : ""}" title="Nivel ${l || "?"} de FACEIT">${l || "?"}</span>`;
  const EN = window.I18N && I18N.lang === "en";
  const RES = { W: [EN ? "W" : "V", "up", "Victoria"], L: [EN ? "L" : "D", "down", "Derrota"], T: [EN ? "D" : "E", "", "Empate"] };
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b || {}) }).then(r => r.json());

  function keyCard(change) {
    return `<section class="card fc-connect">
      <h2>${change ? "Cambiar la clave de FACEIT" : "Conecta tu cuenta de FACEIT"}</h2>
      <ol class="fc-steps">
        <li>Entra en <a href="https://developers.faceit.com/" target="_blank" rel="noopener">developers.faceit.com</a> con tu cuenta de FACEIT.</li>
        <li>En «App Studio» crea una app (el nombre da igual) y abre «API Keys».</li>
        <li>Crea una clave de tipo «Server side», cópiala y pégala aquí.</li>
      </ol>
      <div class="fc-keyrow"><input id="fcKey" type="password" autocomplete="off" spellcheck="false" placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx">
        <button class="btn primary" id="fcKeySave">Guardar y buscar mis partidas</button>${change ? `<button class="btn ghost" id="fcKeyCancel">Cancelar</button>` : ""}</div>
      <p class="aim-note">La clave es gratis y se guarda solo en este PC. No se pide tu contraseña de FACEIT ni se toca el juego ni el anticheat: la app solo lee tus datos públicos con la API oficial. Tu perfil se busca con la cuenta de Steam elegida en la app.</p>
    </section>`;
  }

  function eloChart(x) {
    // Puntos: lecturas del ELO que ha ido apuntando la app
    const pts = (x.elo_log || []).map(e => ({ t: new Date(e.at).getTime(), v: e.elo })).filter(p => p.v != null);
    if (pts.length < 2) return `<p class="aim-note">FACEIT no da tu historial de ELO, solo el actual: la app lo apunta cada vez que se sincroniza y aquí se irá dibujando la evolución según juegues.</p>`;
    const W = 640, H = 170, P = 26;
    let lo = Math.min(...pts.map(p => p.v)), hi = Math.max(...pts.map(p => p.v));
    if (hi - lo < 40) { lo -= 20; hi += 20; }
    // Una lectura tras otra a la misma distancia (entre lecturas puede haber horas o semanas)
    const X = i => P + (W - 2 * P) * i / (pts.length - 1), Y = v => H - P - (H - 2 * P) * (v - lo) / (hi - lo);
    const path = pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
    // Líneas de cambio de nivel dentro del rango
    const lines = (x.levels || []).filter(l => l.from > lo && l.from < hi).map(l =>
      `<line x1="${P}" x2="${W - P}" y1="${Y(l.from)}" y2="${Y(l.from)}" class="fc-ch-lv"/><text x="${W - P}" y="${Y(l.from) - 3}" text-anchor="end" class="fc-ch-t">Nivel ${l.level}</text>`).join("");
    return `<svg class="fc-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Evolución de tu ELO de FACEIT">
      ${lines}
      <text x="${P}" y="${P - 8}" class="fc-ch-t">${n(hi)}</text><text x="${P}" y="${H - 6}" class="fc-ch-t">${n(lo)}</text>
      <path d="${path}" class="fc-ch-line"/>
      ${pts.map((p, i) => `<circle cx="${X(i).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="2.6" class="fc-ch-dot"><title>${n(p.v)} ELO · ${date(new Date(p.t).toISOString())}</title></circle>`).join("")}
    </svg>`;
  }

  function cmpRow(label, a, b, d = 0, suf = "") {
    const better = a != null && b != null && a !== b ? (a > b ? "up" : "down") : "";
    return `<tr><td>${label}</td><td class="n ${better}">${a == null ? "—" : n(a, d) + suf}</td><td class="n">${b == null ? "—" : n(b, d) + suf}</td></tr>`;
  }

  function render() {
    const box = $("#faceitBody"); if (!box || !data) return;
    const x = data, p = x.profile, st = x.state || {};
    setBadge(p && p.level);
    if (!x.has_key) { box.innerHTML = keyCard(false); wireKey(); return; }
    const status = st.running ? `<span class="heat-loading" style="margin:0">Sincronizando con FACEIT…</span>`
      : st.error ? `<span class="down">${esc(st.error)}</span>` : st.message ? esc(st.message) : "";
    const tools = `<div class="fc-tools"><span class="fc-status">${status}${p && p.fetched_at ? `<small>${status ? " · " : ""}actualizado ${date(p.fetched_at)}</small>` : ""}</span>
      <button class="btn sm" id="fcSync"${st.running ? " disabled" : ""}>Actualizar</button><button class="btn sm ghost" id="fcKeyChange">Cambiar clave</button></div>`;
    if (!p) {
      box.innerHTML = `<section class="card fc-empty"><h2>FACEIT</h2>${tools}
        <p>${x.missing ? "No hay ninguna cuenta de FACEIT con la cuenta de Steam elegida en la app. Si juegas FACEIT con otra cuenta de Steam, elígela en Configuración → Mi cuenta." : st.running ? "Buscando tu perfil de FACEIT…" : "Aún no se ha leído tu perfil: pulsa «Actualizar»."}</p></section>`;
      wireTools(); return;
    }
    const nx = x.next || {}, T = x.totals, L20 = x.last20, s = x.streak || {};
    const pct = nx.to ? Math.max(0, Math.min(100, 100 * (p.elo - nx.from) / (nx.to + 1 - nx.from))) : 100;
    const life = (p.stats && p.stats.lifetime) || {};
    const lifeItems = [["Partidas", life["Matches"]], ["% de victorias", life["Win Rate %"], "%"], ["K/D medio", life["Average K/D Ratio"]],
      ["HS % medio", life["Average Headshots %"], "%"], ["Mejor racha", life["Longest Win Streak"]]].filter(i => i[1] != null && i[1] !== "");
    box.innerHTML = `
      <section class="card fc-head">
        <div class="fc-prof">
          ${p.avatar ? `<img class="fc-ava" src="${esc(p.avatar)}" alt="" referrerpolicy="no-referrer">` : `<div class="fc-ava ph" aria-hidden="true"></div>`}
          <div class="fc-who">
            <h2>${p.faceit_url ? `<a href="${esc(p.faceit_url)}" target="_blank" rel="noopener">${esc(p.nickname || "")}</a>` : esc(p.nickname || "")}
              ${p.country ? `<small class="tag">${esc(p.country.toUpperCase())}</small>` : ""}${p.region ? `<small class="tag">${esc(p.region)}</small>` : ""}</h2>
            <div class="fc-elo">${lvBadge(p.level, true)}<div><b>${n(p.elo)}</b> ELO<small>Nivel ${p.level || "?"}</small></div></div>
          </div>
          <div class="fc-next">
            <div class="fc-bar ${lvCls(p.level)}"><i style="width:${pct.toFixed(1)}%"></i></div>
            <div class="fc-bar-l"><span>${n(nx.from)}</span><span>${nx.to ? n(nx.to + 1) : "∞"}</span></div>
            <p>${nx.need ? `Te faltan ${n(nx.need)} ELO para el nivel ${nx.level + 1}` : "Estás en el nivel máximo"}${nx.drop != null ? ` · bajas de nivel si pierdes ${n(nx.drop + 1)} ELO` : ""}</p>
          </div>
        </div>
        ${tools}
      </section>
      ${T ? `<section class="card"><h2>Tus números en FACEIT <small class="tag">${n(x.count)} partidas en la app</small></h2>
        <div class="fc-tiles">
          <div><small>Partidas</small><b>${n(T.matches)}</b><span>${T.wins}${RES.W[0]} · ${T.losses}${RES.L[0]}</span></div>
          <div><small>% de victorias</small><b>${n(T.winrate, 1)} %</b><span>últimas 20: ${n(L20.winrate, 0)} %</span></div>
          <div><small>K/D</small><b>${n(T.kd, 2)}</b><span>últimas 20: ${n(L20.kd, 2)}</span></div>
          <div><small>HS %</small><b>${T.hs == null ? "—" : n(T.hs, 1) + " %"}</b><span>${n(T.kills_avg, 1)} bajas por partida</span></div>
          <div><small>ADR</small><b>${T.adr == null ? "—" : n(T.adr, 1)}</b><span>daño por ronda</span></div>
          <div><small>Racha</small><b class="${s.kind === "W" ? "up" : s.kind === "L" ? "down" : ""}">${s.n ? `${s.n} ${s.kind === "W" ? (s.n === 1 ? "victoria" : "victorias") : s.kind === "L" ? (s.n === 1 ? "derrota" : "derrotas") : (s.n === 1 ? "empate" : "empates")}` : "—"}</b><span>mejor: ${s.best_win} seguidas</span></div>
        </div>
        <div class="fc-form" aria-label="Últimas partidas">${(x.form || []).map(r => `<i class="${(RES[r] || ["", ""])[1]}" title="${(RES[r] || ["", "", "?"])[2]}">${(RES[r] || ["?"])[0]}</i>`).join("")}</div>
        ${lifeItems.length ? `<p class="aim-note"><span>Según FACEIT (toda tu carrera en CS2):</span> ${lifeItems.map(i => `<span>${i[0]}</span> <b>${esc(/^-?\d+\.\d+$/.test(String(i[1])) ? dec(+i[1], String(i[1]).split(".")[1].length) : String(i[1]))}${i[2] || ""}</b>`).join(" · ")}</p>` : ""}
      </section>` : `<section class="card"><h2>Tus números en FACEIT</h2><p class="aim-note">${st.running ? "Bajando tus partidas…" : "Aún no hay partidas de FACEIT en la app."}</p></section>`}
      <div class="fc-cols">
        <section class="card"><h2>Evolución del ELO</h2>${eloChart(x)}</section>
        <section class="card"><h2>FACEIT frente a Premier</h2>
          ${T && x.premier ? `<table class="fc-cmp"><thead><tr><th></th><th>FACEIT</th><th>Premier</th></tr></thead><tbody>
            ${cmpRow("Partidas", T.matches, x.premier.matches)}
            ${cmpRow("% de victorias", T.winrate, x.premier.winrate, 1, " %")}
            ${cmpRow("K/D", T.kd, x.premier.kd, 2)}
            ${cmpRow("HS %", T.hs, x.premier.hs, 1, " %")}
            ${cmpRow("ADR", T.adr, x.premier.adr, 1)}
            ${cmpRow("Bajas por partida", T.kills_avg, x.premier.kills_avg, 1)}
          </tbody></table><p class="aim-note">En verde, donde rindes mejor en FACEIT que en Premier.</p>` : `<p class="aim-note">Hacen falta partidas de FACEIT y de Premier para compararlas.</p>`}
        </section>
      </div>
      ${x.maps.length ? `<section class="card"><h2>Por mapa</h2>
        <table class="fc-maps"><thead><tr><th>Mapa</th><th>Partidas</th><th>% victorias</th><th>K/D</th><th>ADR</th><th>HS %</th></tr></thead><tbody>
        ${x.maps.map(m => `<tr><td><b>${esc(mapName(m.map))}</b></td><td class="n">${m.matches}</td>
          <td class="n"><span class="fc-wr"><i style="width:${m.winrate}%"></i></span>${n(m.winrate, 0)} %</td>
          <td class="n ${m.kd >= 1 ? "up" : "down"}">${n(m.kd, 2)}</td><td class="n">${m.adr == null ? "—" : n(m.adr, 1)}</td><td class="n">${m.hs == null ? "—" : n(m.hs, 0) + " %"}</td></tr>`).join("")}
        </tbody></table></section>` : ""}
      ${x.matches.length ? `<section class="card"><h2>Últimas partidas <small class="tag">pulsa una para ver el detalle</small></h2>
        <ul class="fc-list">${x.matches.map(m => `<li data-mid="${m.id}" tabindex="0" role="button">
          <span class="fc-r ${(RES[m.result] || ["", ""])[1]}">${(RES[m.result] || ["?"])[0]}</span>
          <span class="fc-m"><b>${esc(mapName(m.map))}</b><small>${date(m.played_at)}</small></span>
          <span class="fc-sc">${m.my_score}–${m.enemy_score}</span>
          <span class="fc-kda">${m.kills}/${m.deaths}/${m.assists}<small>K/D/A</small></span>
          <span class="fc-l">${m.rank_value ? lvBadge(m.rank_value) : ""}</span>
          <span class="fc-d ${m.faceit_delta > 0 ? "up" : m.faceit_delta < 0 ? "down" : ""}">${m.faceit_delta != null ? `${m.faceit_delta > 0 ? "+" : ""}${m.faceit_delta} ELO` : m.faceit_elo != null ? `${n(m.faceit_elo)} ELO` : ""}</span>
        </li>`).join("")}</ul></section>` : ""}`;
    wireTools();
    box.querySelectorAll(".fc-list li").forEach(li => {
      const go = () => typeof openMatch === "function" && openMatch(+li.dataset.mid);
      li.onclick = go; li.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } };
    });
  }

  function wireKey() {
    const save = $("#fcKeySave"); if (!save) return;
    const inp = $("#fcKey");
    inp.onkeydown = e => { if (e.key === "Enter") save.click(); };
    save.onclick = async () => {
      save.disabled = true; save.textContent = "Comprobando la clave…";
      const r = await post("/api/faceit/key", { key: inp.value }).catch(() => ({ ok: false, message: "No se pudo guardar la clave" }));
      toast(r.message, 6000);
      if (r.ok) load(); else { save.disabled = false; save.textContent = "Guardar y buscar mis partidas"; inp.focus(); }
    };
    const c = $("#fcKeyCancel"); if (c) c.onclick = render;
  }

  function wireTools() {
    const s = $("#fcSync"); if (s) s.onclick = async () => { const r = await post("/api/faceit/sync"); toast(r.message); load(); };
    const k = $("#fcKeyChange"); if (k) k.onclick = () => {
      $("#faceitBody").insertAdjacentHTML("afterbegin", keyCard(true)); k.disabled = true; wireKey(); $("#fcKey").focus();
    };
    clearTimeout(pollT);
    if (data.state && data.state.running) pollT = setTimeout(() => load(false), 3000);
  }

  async function load(auto = true) {
    const box = $("#faceitBody"); if (!box) return;
    if (!data) box.innerHTML = `<div class="card empty loading">Cargando FACEIT…</div>`;
    try { data = await api("/api/faceit" + (auto ? "?auto=1" : "")); } catch { box.innerHTML = `<div class="card empty">No se pudo leer FACEIT.</div>`; return; }
    if (curView() !== "faceit") { setBadge(data.profile && data.profile.level); return; }
    render();
  }

  function curView() { return location.hash === "#faceit" ? "faceit" : ""; }

  // Nivel de FACEIT a la derecha de la pestaña del menú
  function setBadge(l) {
    const b = $("#faceitBadge"); if (!b) return;
    b.hidden = !l; b.textContent = l || ""; b.className = `fc-side-lv ${lvCls(l)}`;
    if (l) b.title = `Nivel ${l} de FACEIT`;
  }

  window.loadFaceit = load;
  if (location.hash === "#faceit") load();
  else api("/api/faceit").then(d => setBadge(d.profile && d.profile.level)).catch(() => { });
})();
