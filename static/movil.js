"use strict";
// =====================================================================
// Móvil con el PC apagado (solo en el servidor del móvil, con candado).
// Nivel 1: al abrir la app en casa el móvil se guarda casi todo de una vez (cs2stats/movil.py dice qué) y lo enseña
//   con el PC apagado. static/sw.js guarda cada respuesta; aquí solo se piden todas, de cuatro en cuatro.
// Nivel 2: si en el PC se activa, el móvil se lleva tus claves de FACEIT y Leetify y, con el PC apagado, les
//   pregunta directamente por tus partidas nuevas (las dos webs dejan hacerlo desde el navegador).
// Usa $, esc, toast y qs de app.js.
// =====================================================================
(() => {
  const ON = !!document.documentElement.dataset.movil;
  const LS_SYNC = "cs2m.sync", LS_AUTO = "cs2m.autosync", LS_KEYS = "cs2m.keys", LS_NEW = "cs2m.nuevas";
  const AUTO_EVERY = 30 * 60e3, CONC = 4;
  const get = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
  const set = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { } };
  const EN = () => window.I18N && I18N.lang === "en", L = (es, en) => EN() ? en : es;   // frases con datos: enteras en cada idioma
  const nf = v => Number(v).toLocaleString(window.NUMLOC || "es-ES");
  function ago(t) {
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 90) return L("hace un momento", "just now");
    if (s < 3600) return L(`hace ${Math.round(s / 60)} min`, `${Math.round(s / 60)} min ago`);
    if (s < 86400) return L(`hace ${Math.round(s / 3600)} h`, `${Math.round(s / 3600)} h ago`);
    const d = Math.round(s / 86400);
    return d === 1 ? L("hace 1 día", "1 day ago") : L(`hace ${d} días`, `${d} days ago`);
  }
  const mb = b => (b / 1048576).toLocaleString(window.NUMLOC || "es-ES", { maximumFractionDigits: b > 1e8 ? 0 : 1 }) + " MB";
  // En casa: dirección de la red local o el nombre del PC. Fuera: Tailscale (100.64.0.0/10 o *.ts.net)
  function isHome() {
    const h = location.hostname;
    if (/\.ts\.net$/i.test(h) || /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(h)) return false;
    return /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.)/.test(h) || /\.(local|lan|home)$/i.test(h) || h === "localhost" || !h.includes(".");
  }
  const canSave = () => ON && window.isSecureContext && "serviceWorker" in navigator && "caches" in window;

  // ------------------------------------------------------------ nivel 1: sincronizar
  let running = null, chipEl = null, listeners = [];
  const emit = () => listeners.forEach(f => { try { f(); } catch { } });
  function chip(done, total, msg) {
    if (!chipEl) {
      chipEl = document.createElement("div");
      chipEl.className = "mv-chip"; chipEl.setAttribute("role", "status");
      document.body.appendChild(chipEl);
    }
    clearTimeout(chipEl._t);
    chipEl.innerHTML = msg ? `<span>${esc(msg)}</span>` : `<span>${L(`Guardando en el móvil para verlo sin el PC… ${nf(done)} de ${nf(total)}`, `Saving to your phone to view without the PC… ${nf(done)} of ${nf(total)}`)}</span>
      <i style="--p:${total ? (100 * done / total).toFixed(1) : 0}%"></i>`;
    if (msg) chipEl._t = setTimeout(() => { chipEl?.remove(); chipEl = null; }, 3500);
  }
  async function waitController() {
    if (navigator.serviceWorker.controller) return true;
    try { await navigator.serviceWorker.ready; } catch { return false; }
    if (navigator.serviceWorker.controller) return true;
    await new Promise(r => { navigator.serviceWorker.addEventListener("controllerchange", r, { once: true }); setTimeout(r, 6000); });
    return !!navigator.serviceWorker.controller;
  }

  function sync({ manual = false } = {}) {
    if (!canSave()) { if (manual) toast("Este móvil no puede guardar la app (hace falta el candado: Configuración → Ver en el móvil)", 6000); return Promise.resolve(null); }
    if (running) return running;
    running = (async () => {
      let list;
      try {
        const r = await fetch("/api/movil/sync-list", { cache: "no-store", credentials: "same-origin" });
        if (!r.ok) throw new Error(r.status);
        list = await r.json();
      } catch {
        if (manual) toast("No llego al PC: sincroniza cuando esté encendido", 5000);
        return null;
      }
      if (!(await waitController())) { if (manual) toast("Vuelve a abrir la app y prueba otra vez", 5000); return null; }
      try { if (navigator.storage && navigator.storage.persist) set("cs2m.persist", await navigator.storage.persist()); } catch { }
      set(LS_KEYS, list.keys ? { ...list.keys, at: Date.now() } : null);
      const q = typeof qs === "function" ? qs() : "";
      const urls = new Set([...list.shell, ...list.data, ...list.images,
        ...list.filtered.map(t => t.replace("{q}", q)), ...list.filtered.map(t => t.replace("{q}", ""))]);
      // Y todo lo que el móvil ya tenía guardado (otras partidas, otros filtros): se pone al día
      try {
        const c = await caches.open("cs2-data-v1");
        for (const k of await c.keys()) { const u = new URL(k.url); if (u.origin === location.origin) urls.add(u.pathname + u.search); }
      } catch { }
      const todo = [...urls], total = todo.length;
      let done = 0, fail = 0;
      chip(0, total); emit();
      const worker = async () => {
        while (todo.length) {
          const u = todo.shift();
          try {
            const r = await fetch(u, { cache: "no-cache", credentials: "same-origin" });
            if (!r.ok) fail++;
            await r.blob();
          } catch { fail++; }
          done++;
          if (done % 5 === 0 || done === total) chip(done, total);
        }
      };
      await Promise.all(Array.from({ length: CONC }, worker));
      let usage = null;
      try { usage = (await navigator.storage.estimate()).usage; } catch { }
      const res = { at: Date.now(), n: total - fail, fail, usage, latest: list.latest || null, home: isHome() };
      set(LS_SYNC, res);
      chip(0, 0, fail > total / 3 ? "Sincronización a medias: el PC dejó de contestar" : L(`Listo: ${nf(total - fail)} cosas guardadas para verlas sin el PC`, `Done: ${nf(total - fail)} items saved to view without the PC`));
      return res;
    })().finally(() => { running = null; emit(); });
    return running;
  }

  // ------------------------------------------------------------ nivel 2: partidas nuevas sin el PC
  const FACEIT = "https://open.faceit.com/data/v4", LEETIFY = "https://api-public.cs-prod.leetify.com";
  async function getJSON(url, key) {
    const r = await fetch(url, { headers: { Authorization: "Bearer " + key, Accept: "application/json" }, cache: "no-store", credentials: "omit" });
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  }
  const MAP = m => typeof MAPS === "function" ? MAPS(m) : String(m || "").replace(/^de_|^cs_/, "").replace(/^./, c => c.toUpperCase());
  const SHOW = 10;
  async function checkNew() {
    const k = get(LS_KEYS), s = get(LS_SYNC);
    if (!k) return null;
    const since = (s && s.latest ? new Date(s.latest).getTime() : (s && s.at) || 0) + 60e3;
    const out = { at: Date.now(), since, games: [], faceit: null, leetify: null, errors: [] };
    const jobs = [];
    if (k.faceit) jobs.push((async () => {
      try {
        const [p, h] = await Promise.all([
          getJSON(`${FACEIT}/players/${encodeURIComponent(k.faceit.player_id)}`, k.faceit.key),
          getJSON(`${FACEIT}/players/${encodeURIComponent(k.faceit.player_id)}/history?game=cs2&offset=0&limit=15`, k.faceit.key)]);
        const g = (p.games || {}).cs2 || {};
        out.faceit = { elo: g.faceit_elo, level: g.skill_level, before: k.faceit.elo };
        for (const it of h.items || []) {
          const t = (it.finished_at || it.started_at || 0) * 1000;
          if (t <= since) continue;
          const mine = Object.entries(it.teams || {}).find(([, tm]) => (tm.players || []).some(x => x.player_id === k.faceit.player_id));
          const win = mine && it.results ? it.results.winner === mine[0] : null;
          out.games.push({ src: "FACEIT", t, win, map: "", score: "", rating: null, id: it.match_id });
        }
      } catch (e) { out.errors.push("FACEIT" + (e.message === "401" || e.message === "403" ? " (clave no válida)" : "")); }
    })());
    if (k.leetify) jobs.push((async () => {
      try {
        const p = await getJSON(`${LEETIFY}/v3/profile?steam64_id=${encodeURIComponent(k.leetify.steam64)}`, k.leetify.key);
        out.leetify = { premier: (p.ranks || {}).premier ?? null };
        for (const m of p.recent_matches || []) {
          const t = new Date(m.finished_at).getTime();
          if (!(t > since)) continue;
          const sc = Array.isArray(m.score) ? m.score.join("–") : "";
          const src = m.data_source === "faceit" ? "FACEIT" : m.data_source === "matchmaking" ? (m.rank_type === 11 || /premier/i.test(m.rank_type || "") ? "Premier" : "Matchmaking") : "Leetify";
          out.games.push({ src, t,
            win: m.outcome === "win" ? true : m.outcome === "loss" ? false : null, tie: m.outcome === "tie",
            map: MAP(m.map_name), score: sc, rating: m.leetify_rating != null ? m.leetify_rating * 100 : null, fromL: true });
        }
      } catch (e) { out.errors.push("Leetify" + (e.message === "401" || e.message === "403" ? L(" (clave no válida)", " (invalid key)") : "")); }
    })());
    await Promise.all(jobs);
    // Una partida de FACEIT que también trae Leetify: se queda la de Leetify (tiene mapa y marcador)
    const lf = out.games.filter(g => g.fromL && g.src === "FACEIT");
    out.games = out.games.filter(g => g.fromL || !lf.some(x => Math.abs(x.t - g.t) < 15 * 60e3)).sort((a, b) => b.t - a.t);
    set(LS_NEW, out);
    return out;
  }
  function newCardHTML(d) {
    if (!d) return "";
    const when = t => new Date(t).toLocaleString(EN() ? "en-GB" : "es-ES", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    const fe = d.faceit && d.faceit.elo != null ? d.faceit : null;
    const dl = fe && fe.before != null ? fe.elo - fe.before : null;
    const rows = d.games.slice(0, SHOW).map(g => `<li class="${g.win === true ? "w" : g.win === false ? "l" : ""}"><span class="mv-res">${g.win === true ? "V" : g.win === false ? "D" : g.tie ? "E" : "·"}</span>
        <span class="mv-g"><b>${esc(g.map || L("Partida", "Match"))}${g.score ? " " + esc(g.score) : ""}</b><small>${esc(g.src)} · ${esc(when(g.t))}</small></span>
        ${g.rating != null ? `<span class="mv-rt" title="Rating de Leetify">${(g.rating > 0 ? "+" : "") + Number(g.rating).toLocaleString(window.NUMLOC || "es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span>` : ""}</li>`).join("");
    return `<div class="mv-new-head"><h2>Partidas nuevas sin el PC</h2><small>${L(`Consultado ${esc(ago(d.at))} directamente a FACEIT y Leetify`, `Checked ${esc(ago(d.at))} directly with FACEIT and Leetify`)}</small></div>
      ${fe || (d.leetify && d.leetify.premier) ? `<div class="mv-kpis">
        ${fe ? `<span><b>${nf(fe.elo)}</b> ${L("ELO de FACEIT", "FACEIT ELO")}${dl ? ` <em class="${dl > 0 ? "up" : "down"}">${dl > 0 ? "+" : ""}${nf(dl)}</em>` : ""}</span>` : ""}
        ${d.leetify && d.leetify.premier ? `<span><b>${nf(d.leetify.premier)}</b> Premier (Leetify)</span>` : ""}</div>` : ""}
      ${rows ? `<ul class="mv-list">${rows}</ul>${d.games.length > SHOW ? `<p class="muted">${L(`Y ${d.games.length - SHOW} más.`, `And ${d.games.length - SHOW} more.`)}</p>` : ""}` : `<p class="muted">Ninguna partida nueva desde la última vez que el móvil habló con el PC.</p>`}
      ${d.errors.length ? `<p class="err">${L("No se pudo consultar", "Couldn't check")}: ${esc(d.errors.join(", "))}</p>` : ""}
      <p class="aim-note">Cuando el PC se encienda, importará estas partidas con todo el detalle.</p>
      <button class="btn sm ghost" type="button" data-mv="check">Comprobar otra vez</button>`;
  }
  async function showNewCard(fresh = true) {
    if (!get(LS_KEYS)) return;
    const host = $("#viewStats"); if (!host) return;
    let box = $("#mvNew");
    if (!box) {
      box = document.createElement("section");
      box.id = "mvNew"; box.className = "card mv-new";
      host.prepend(box);
      box.addEventListener("click", e => { if (e.target.closest('[data-mv="check"]')) { box.classList.add("loading-soft"); checkNew().then(d => { box.classList.remove("loading-soft"); box.innerHTML = newCardHTML(d); }); } });
    }
    const old = get(LS_NEW);
    if (old) box.innerHTML = newCardHTML(old);
    else box.innerHTML = `<div class="mv-new-head"><h2>Partidas nuevas sin el PC</h2><small>Preguntando a FACEIT y Leetify…</small></div>`;
    if (fresh) { const d = await checkNew(); if (d) box.innerHTML = newCardHTML(d); }
  }

  // ------------------------------------------------------------ ajustes (en el móvil)
  function settingsHTML() {
    if (!canSave()) return "";
    const s = get(LS_SYNC), k = get(LS_KEYS), auto = localStorage.getItem(LS_AUTO) !== "0";
    return `<b>Con el PC apagado</b>
      <p>${running ? "Sincronizando ahora…" : s ? L(`Sincronizado ${esc(ago(s.at))}: ${nf(s.n)} cosas guardadas`, `Synced ${esc(ago(s.at))}: ${nf(s.n)} items saved`) + (s.usage ? ` (${mb(s.usage)})` : "") + "." : "Aún no se ha sincronizado: de momento solo se guarda lo que vas abriendo."}</p>
      <div class="save-btns"><button class="btn sm primary" type="button" data-mv="sync" ${running ? "disabled" : ""}>Sincronizar ahora</button></div>
      <label class="switch"><input type="checkbox" data-mv="auto" ${auto ? "checked" : ""}> Sincronizar sola al abrirla en casa (como mucho cada 30 min)</label>
      <p class="aim-note">Se guardan todas las pestañas con tus filtros, el detalle de tus últimas 40 partidas, las dos últimas repeticiones 2D, los mapas y lo que ya habías abierto.${get("cs2m.persist") === false ? " El navegador podría borrarlo si le falta espacio." : ""}</p>
      <p class="aim-note">${k ? L(`Este móvil tiene tus claves de ${[k.faceit && "FACEIT", k.leetify && "Leetify"].filter(Boolean).join(" y ")}: con el PC apagado verás tus partidas nuevas.`, `This phone has your ${[k.faceit && "FACEIT", k.leetify && "Leetify"].filter(Boolean).join(" and ")} keys: with the PC off you'll see your new matches.`) + ` <button class="link" type="button" data-mv="forget">Quitarlas de este móvil</button>`
        : "Para ver tus partidas nuevas con el PC apagado, activa en el PC «Partidas nuevas sin el PC» (Configuración → Ver en el móvil) y sincroniza."}</p>`;
  }
  function renderSettings(box) {
    if (!box) return;
    const draw = () => { if (!box.isConnected) { listeners = listeners.filter(f => f !== draw); return; } box.innerHTML = settingsHTML(); box.hidden = !box.innerHTML; };
    listeners.push(draw);
    draw();
    box.onclick = e => {
      const b = e.target.closest("[data-mv]"); if (!b) return;
      if (b.dataset.mv === "sync") sync({ manual: true });
      else if (b.dataset.mv === "forget") { set(LS_KEYS, null); set(LS_NEW, null); $("#mvNew")?.remove(); toast("Claves quitadas de este móvil"); draw(); }
    };
    box.onchange = e => { if (e.target.dataset.mv === "auto") localStorage.setItem(LS_AUTO, e.target.checked ? "1" : "0"); };
  }

  window.Movil = { sync, checkNew, renderSettings, last: () => get(LS_SYNC), ago, showNewCard, isHome };
  if (!canSave()) return;

  // Sin conexión con el PC: tarjeta de partidas nuevas (una vez por visita)
  let shown = false;
  navigator.serviceWorker.addEventListener("message", e => {
    const m = e.data || {};
    if (m.type === "offline" && !shown && get(LS_KEYS)) { shown = true; setTimeout(() => showNewCard(true), 800); }
    if (m.type === "online") $("#mvNew")?.remove();
  });
  // Al abrirla en casa: sincroniza sola si hace rato
  const last = get(LS_SYNC);
  if (localStorage.getItem(LS_AUTO) !== "0" && isHome() && (!last || Date.now() - last.at > AUTO_EVERY))
    setTimeout(() => sync(), 8000);
})();
