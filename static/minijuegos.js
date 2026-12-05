// ============================================================ MINIJUEGOS
// Cada minijuego tiene su propia página (#minijuegos/<id>) y su apartado en el menú lateral.
// Se guardan en localStorage con claves «cs2fp.*», así que también quedan en el servidor (como el resto de opciones).
window.Minijuegos = (() => {
  const E = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const eur = v => (v < 0 ? "-" : "") + Math.abs(v).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" }) + " €";
  const games = [];
  let cur = null;

  function register(g) { games.push(g); }

  function lobby(el) {
    el.innerHTML = `<section class="card mj-lobby"><h2>Minijuegos</h2><p class="muted">Para los ratos de cola o entre partidas. Todo es de mentira: nada usa dinero real ni toca tu inventario de Steam.</p>
      <div class="mj-cards">${games.map(g => `<a class="mj-card" href="#minijuegos/${g.id}"><span class="mj-ico">${g.icon}</span><b>${E(g.name)}</b><small>${E(g.desc)}</small></a>`).join("")}</div></section>`;
  }

  // Lo llama showView() al entrar en Minijuegos o cambiar de juego
  function show(id) {
    const el = document.getElementById("mjBody");
    const g = games.find(x => x.id === id);
    if (cur && cur !== g) { cur.unmount?.(); cur = null; }
    document.querySelectorAll("#sideSubGames a").forEach(a => a.classList.toggle("cur", a.dataset.game === (g?.id || "")));
    if (!g) { lobby(el); return "Minijuegos"; }
    if (cur !== g) { cur = g; g.mount(el); }
    return g.name;
  }
  function hide() { if (cur) { cur.unmount?.(); cur = null; } }

  return { register, show, hide, eur, E, games };
})();

// ------------------------------------------------------------ Case Clicker
// Haces clic para ganar dinero, compras mejoras y abres cajas. Las 42 cajas de armas de CS2 son las reales,
// con sus skins e imágenes (static/cajas.json, sacado de CSGO-API con tools/cajas_case_clicker.py; las
// imágenes vienen de los servidores de Steam). Las probabilidades por rareza son las de CS; los precios y
// valores son del juego: de la caja más nueva (la más barata) a la más antigua (la más cara), como en el
// mercado real, y las cajas se van desbloqueando según el dinero máximo que has llegado a tener.
Minijuegos.register((() => {
  const { eur, E } = Minijuegos;
  const KEY = "cs2fp.caseclicker", INV_MAX = 400, OFFLINE_MAX = 2 * 3600, PREVIEW = 2;
  const RAR = [   // probabilidad, valor = precio de la caja × [mín, máx]
    { id: "mil", name: "Militar", col: "#4b69ff", p: .7992, v: [.15, .6] },
    { id: "res", name: "Restringido", col: "#8847ff", p: .1598, v: [.6, 2] },
    { id: "cla", name: "Clasificado", col: "#d32ce6", p: .032, v: [2.5, 6] },
    { id: "cov", name: "Encubierto", col: "#eb4b4b", p: .0064, v: [8, 22] },
    { id: "gold", name: "Excepcional ★", col: "#e4ae39", p: .0026, v: [30, 110] },
  ];
  const WEAR = [[.07, "Recién fabricado", 1.25], [.15, "Casi nuevo", 1.05], [.38, "Algo desgastado", .9], [.45, "Bastante desgastado", .8], [1, "Deplorable", .7]];
  // Precio de la caja n.º i (0 = la más nueva): ×1,35 cada una, de 1 € a unos 220.000 €, redondeado a 2 cifras
  const price = i => { const p = Math.pow(1.35, i), m = Math.pow(10, Math.floor(Math.log10(p)) - 1); return Math.round(p / m) * m; };
  const caseName = n => "Caja " + n.replace(/ Weapon Case/, "").replace(/ Case/, "");
  let DATA = null, CASES = [];
  async function loadData() {
    if (DATA) return;
    const d = await fetch("/static/cajas.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    DATA = d;
    CASES = d.cases.map((c, i) => ({ ...c, name: caseName(c.name), price: price(i), year: c.date.slice(0, 4) }));
  }
  const IMG = (h, big) => h ? `${DATA.base}${h}/${big ? "512fx384f" : "256fx192f"}` : "";

  const UPG = [
    { id: "click", name: "Dedo de acero", desc: "+0,10 € por clic", base: 1.5, k: 1.18 },
    { id: "bot", name: "Bot de farmeo", desc: "+0,10 €/s", base: 6, k: 1.16 },
    { id: "crit", name: "Headshot", desc: "+4 % de clic ×10 (máx. 10)", base: 20, k: 1.6, max: 10 },
    { id: "market", name: "Contactos en el mercado", desc: "+4 % al vender (máx. 10)", base: 40, k: 1.7, max: 10 },
    { id: "server", name: "Servidor de farmeo", desc: "+1,50 €/s", base: 120, k: 1.17 },
    { id: "mouse", name: "Ratón gaming", desc: "+2 € por clic", base: 900, k: 1.2 },
    { id: "farm", name: "Granja de servidores", desc: "+20 €/s", base: 2500, k: 1.18 },
    { id: "dc", name: "Centro de datos", desc: "+300 €/s", base: 60000, k: 1.19 },
    { id: "net", name: "Red mundial de bots", desc: "+4.000 €/s", base: 1.2e6, k: 1.2 },
  ];
  const fresh = () => ({ money: 0, total: 0, peak: 0, clicks: 0, opened: 0, best: null, lvl: {}, inv: [], fast: false, sel: null, t: Date.now() });
  let S, el, tick, saveT, spinning = false, lastFrame = 0, ticks = 0, alive = 0;

  const load = () => { try { const s = Object.assign(fresh(), JSON.parse(localStorage.getItem(KEY) || "{}")); s.peak = Math.max(s.peak || 0, s.money); return s; } catch { return fresh(); } };
  const save = () => { S.t = Date.now(); try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { } };
  const lv = id => S.lvl[id] || 0;
  const perClick = () => .1 + .1 * lv("click") + 2 * lv("mouse");
  const perSec = () => .1 * lv("bot") + 1.5 * lv("server") + 20 * lv("farm") + 300 * lv("dc") + 4000 * lv("net");
  const sellMult = () => 1 + .04 * lv("market");
  const cost = u => u.base * Math.pow(u.k, lv(u.id));
  const rnd = (a, b) => a + Math.random() * (b - a);
  // Una caja está desbloqueada cuando has llegado a tener su precio alguna vez (la primera, siempre)
  const unlocked = c => c === CASES[0] || S.peak >= c.price;
  const shownUpg = u => lv(u.id) > 0 || u.base <= Math.max(S.peak, 6) * 2.5;   // las mejoras caras aparecen al acercarte
  const selCase = () => CASES.find(c => c.id === S.sel && unlocked(c)) || CASES.filter(unlocked).pop();
  const short = n => Math.abs(n) >= 1e6 ? (n / 1e6).toLocaleString("es-ES", { maximumFractionDigits: 1 }) + " M€" : eur(n);

  function roll(c) {
    let x = Math.random(), r = RAR[0];
    for (const it of RAR) { if (x < it.p) { r = it; break; } x -= it.p; }
    const pool = c.items[r.id], [n, img] = pool[Math.floor(Math.random() * pool.length)];
    const fl = Math.random() * (r.id === "gold" ? .5 : 1);
    const w = WEAR.find(w => fl < w[0]), st = Math.random() < .1;
    const value = Math.round(c.price * rnd(...r.v) * w[2] * (st ? 1.6 : 1) * 100) / 100;
    return { n, img, r: r.id, w: w[1], f: +fl.toFixed(4), st, v: value, c: c.id };
  }
  const rar = id => RAR.find(r => r.id === id);
  const tile = (it, extra = "") => `<div class="cc-item ${extra}" style="--rc:${rar(it.r).col}">${it.img
      ? `<img class="cc-img" src="${IMG(it.img, extra === "big")}" alt=""${extra === "inv" ? ` loading="lazy"` : ""} decoding="async">` : `<span class="cc-gun">${it.r === "gold" ? "★" : "▰"}</span>`}
    <b title="${E(it.n)}">${E(it.n)}</b><small>${it.st ? "StatTrak™ · " : ""}${E(it.w)}</small></div>`;

  // Lo que trae la caja elegida, de lo más raro a lo más común; los objetos excepcionales, en una sola ficha
  function contents(c) {
    const can = S.money >= c.price;
    const skin = (x, r) => `<div class="cc-skin" style="--rc:${rar(r).col}" title="${E(x[0])} · ${rar(r).name}"><img src="${IMG(x[1])}" alt="" loading="lazy" decoding="async"><small>${E(x[0])}</small></div>`;
    const g = c.items.gold;
    return `<div class="cc-sel">
      <img class="cc-selimg" src="${IMG(c.img, true)}" alt="">
      <div><b>${E(c.name)}</b><small class="muted">${c.year} · ${c.items.mil.length + c.items.res.length + c.items.cla.length + c.items.cov.length} skins + ${g.length} objetos excepcionales</small></div>
      <button class="btn cc-open" ${!can || spinning ? "disabled" : ""}>Abrir por ${eur(c.price)}</button></div>
      <div class="cc-skins">${["cov", "cla", "res", "mil"].map(r => c.items[r].map(x => skin(x, r)).join("")).join("")}
        <div class="cc-skin gold" style="--rc:${rar("gold").col}" title="${E(g.map(x => x[0]).join(" · "))}"><img src="${IMG(g[0][1])}" alt="" loading="lazy" decoding="async"><small>★ Cuchillo o guantes (${g.length})</small></div></div>`;
  }

  function html() {
    const vis = CASES.filter(unlocked), next = CASES.filter(c => !unlocked(c)), sel = selCase();
    return `<section class="card cc">
      <div class="cc-top">
        <div><div class="cc-money">${eur(S.money)}</div><div class="muted cc-rate">${eur(perClick())} por clic · ${eur(perSec())}/s</div></div>
        <div class="cc-stats muted">Cajas abiertas: <b>${S.opened.toLocaleString("es-ES", { useGrouping: "always" })}</b> · Clics: <b>${S.clicks.toLocaleString("es-ES", { useGrouping: "always" })}</b>
          · Cajas: <b>${vis.length} de ${CASES.length}</b>
          ${S.best ? ` · Mejor: <b style="color:${rar(S.best.r).col}">${E(S.best.n)} (${eur(S.best.v)})</b>` : ""}</div>
      </div>
      <div class="cc-grid">
        <div class="cc-left">
          <button class="cc-click" aria-label="Haz clic para ganar dinero"><span>CLIC</span></button>
          <h3>Mejoras</h3>
          <div class="cc-upg">${UPG.filter(shownUpg).map(u => {
            const full = u.max && lv(u.id) >= u.max, c = cost(u);
            return `<button data-u="${u.id}" ${full || S.money < c ? "disabled" : ""}><b>${E(u.name)} <small>nv. ${lv(u.id)}</small></b><small>${E(u.desc)}</small><span>${full ? "Máx." : short(c)}</span></button>`;
          }).join("")}</div>
        </div>
        <div class="cc-right">
          <div class="cc-cases">${vis.map(c => `<button class="cc-case${c === sel ? " cur" : ""}${S.money < c.price ? " poor" : ""}" data-c="${c.id}" aria-pressed="${c === sel}">
              <img src="${IMG(c.img)}" alt="" loading="lazy" decoding="async"><b>${E(c.name)}</b><span>${short(c.price)}</span></button>`).join("")}
            ${next.slice(0, PREVIEW).map(c => `<button class="cc-case locked" disabled title="Se desbloquea cuando llegues a tener ${eur(c.price)}">
              <img src="${IMG(c.img)}" alt="" loading="lazy" decoding="async"><b>${E(c.name)}</b><span>🔒 ${short(c.price)}</span></button>`).join("")}
          </div>
          ${next.length > PREVIEW ? `<p class="muted cc-more">${next.length - PREVIEW} cajas más por descubrir: las más antiguas son las más caras.</p>` : ""}
          <div class="cc-content">${contents(sel)}</div>
          <label class="cc-fast"><input type="checkbox" ${S.fast ? "checked" : ""}> Apertura rápida</label>
          <div class="cc-reel" hidden><div class="cc-strip"></div><i class="cc-mark"></i></div>
          <div class="cc-won"></div>
          <div class="cc-invh"><h3>Inventario <small class="muted">${S.inv.length} · ${eur(S.inv.reduce((a, i) => a + i.v, 0) * sellMult())}</small></h3>
            ${S.inv.length ? `<button class="btn ghost sm cc-sellall">Vender todo</button>` : ""}</div>
          <div class="cc-inv">${S.inv.length ? S.inv.map((it, i) => `<div class="cc-slot" data-i="${i}" title="Vender por ${eur(it.v * sellMult())}">${tile(it, "inv")}<span class="cc-price">${eur(it.v * sellMult())}</span></div>`).join("")
            : `<div class="empty">Abre una caja para empezar tu inventario.</div>`}</div>
        </div>
      </div>
      <p class="muted cc-foot">Probabilidades: Militar 79,92 % · Restringido 15,98 % · Clasificado 3,20 % · Encubierto 0,64 % · Excepcional 0,26 % · StatTrak™ 10 %. Haz clic en un objeto del inventario para venderlo.
        Cajas, skins e imágenes: CS2 (datos de CSGO-API); precios y valores, del juego.
        <button class="btn ghost sm cc-reset">Empezar de cero</button></p>
    </section>`;
  }

  function render() {
    const reel = el.querySelector(".cc-reel"), won = el.querySelector(".cc-won"), inv = el.querySelector(".cc-inv")?.scrollTop;
    const keep = spinning ? [reel?.outerHTML, won?.innerHTML] : [null, won?.innerHTML];
    el.innerHTML = html();
    if (keep[0]) el.querySelector(".cc-reel").outerHTML = keep[0];
    if (keep[1]) el.querySelector(".cc-won").innerHTML = keep[1];
    if (inv) el.querySelector(".cc-inv").scrollTop = inv;
    bind();
  }
  // Solo el dinero y los botones que dependen de él (sin redibujar todo a cada clic). Si se desbloquea una
  // caja o aparece una mejora nueva, sí se redibuja
  let shown = "";
  function light() {
    const m = el.querySelector(".cc-money"); if (!m) return;
    const key = CASES.filter(unlocked).length + "/" + UPG.filter(shownUpg).length;
    if (shown && key !== shown && !spinning) { shown = key; return render(); }
    shown = key;
    m.textContent = eur(S.money);
    el.querySelectorAll(".cc-upg button").forEach(b => { const u = UPG.find(x => x.id === b.dataset.u); b.disabled = (u.max && lv(u.id) >= u.max) || S.money < cost(u); });
    el.querySelectorAll(".cc-case:not(.locked)").forEach(b => b.classList.toggle("poor", S.money < CASES.find(c => c.id === b.dataset.c).price));
    const o = el.querySelector(".cc-open"); if (o) o.disabled = spinning || S.money < selCase().price;
  }
  const earn = v => { S.money += v; S.total += v; if (S.money > S.peak) S.peak = S.money; };
  const queueSave = () => { clearTimeout(saveT); saveT = setTimeout(save, 1500); };

  function float(x, y, txt, crit) {
    const f = document.createElement("span");
    f.className = "cc-float" + (crit ? " crit" : ""); f.textContent = txt;
    f.style.left = x + "px"; f.style.top = y + "px";
    el.querySelector(".cc").appendChild(f);
    setTimeout(() => f.remove(), 900);
  }

  async function open(c) {
    if (spinning || S.money < c.price) return;
    spinning = true; S.money -= c.price; S.opened++;
    const win = roll(c);
    const reel = el.querySelector(".cc-reel"), strip = reel.querySelector(".cc-strip");
    el.querySelector(".cc-won").innerHTML = "";
    light();
    const N = 46, W = 38, items = Array.from({ length: N }, (_, i) => i === W ? win : roll(c));
    strip.innerHTML = items.map(it => tile(it)).join("");
    reel.hidden = false;
    strip.style.transition = "none"; strip.style.transform = "translateX(0)"; void strip.offsetWidth;
    const cell = strip.children[0].getBoundingClientRect().width + 8;
    const target = W * cell + cell / 2 - reel.clientWidth / 2 + rnd(-cell * .35, cell * .35);
    const rm = document.documentElement.classList.contains("rm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
    const ms = S.fast || rm ? 350 : 4800;
    strip.style.transition = `transform ${ms}ms cubic-bezier(.12,.8,.18,1)`;
    strip.style.transform = `translateX(${-target}px)`;
    await new Promise(r => setTimeout(r, ms + 80));
    if (S.inv.length >= INV_MAX) S.money += S.inv.shift().v * sellMult();   // inventario lleno: se vende el más antiguo
    S.inv.unshift(win);
    if (!S.best || win.v > S.best.v) S.best = win;
    spinning = false;
    save(); render();
    el.querySelector(".cc-won").innerHTML = `<div class="cc-drop" style="--rc:${rar(win.r).col}">${tile(win, "big")}
      <div><b>${E(rar(win.r).name)}</b> · float ${win.f.toFixed(4).replace(".", ",")}<br>Valor: <b>${eur(win.v * sellMult())}</b> <small class="muted">(${E(c.name)}: ${eur(c.price)})</small></div></div>`;
  }

  function bindOpen() { const o = el.querySelector(".cc-open"); if (o) o.onclick = () => open(selCase()); }

  function bind() {
    const btn = el.querySelector(".cc-click");
    btn.onclick = e => {
      let v = perClick(); const crit = Math.random() < .04 * lv("crit");
      if (crit) v *= 10;
      earn(v); S.clicks++;
      const r = el.querySelector(".cc").getBoundingClientRect();
      float((e.clientX || r.left + 120) - r.left, (e.clientY || r.top + 160) - r.top, "+" + eur(v), crit);
      btn.classList.remove("hit"); void btn.offsetWidth; btn.classList.add("hit");
      light(); queueSave();
    };
    el.querySelectorAll(".cc-upg button").forEach(b => b.onclick = () => {
      const u = UPG.find(x => x.id === b.dataset.u), c = cost(u);
      if (S.money < c || (u.max && lv(u.id) >= u.max)) return;
      S.money -= c; S.lvl[u.id] = lv(u.id) + 1; save(); render();
    });
    el.querySelectorAll(".cc-case:not(.locked)").forEach(b => b.onclick = () => {
      if (spinning) return;
      S.sel = b.dataset.c; save();
      el.querySelectorAll(".cc-case").forEach(x => { x.classList.toggle("cur", x === b); x.setAttribute("aria-pressed", String(x === b)); });
      el.querySelector(".cc-content").innerHTML = contents(selCase()); bindOpen();
    });
    bindOpen();
    el.querySelector(".cc-fast input").onchange = e => { S.fast = e.target.checked; save(); };
    el.querySelectorAll(".cc-slot").forEach(s => s.onclick = () => {
      const it = S.inv.splice(+s.dataset.i, 1)[0]; if (!it) return;
      earn(it.v * sellMult()); save(); render();
    });
    const all = el.querySelector(".cc-sellall");
    if (all) all.onclick = () => { earn(S.inv.reduce((a, i) => a + i.v, 0) * sellMult()); S.inv = []; save(); render(); };
    el.querySelector(".cc-reset").onclick = () => {
      if (!confirm("¿Borrar tu partida de Case Clicker (dinero, mejoras e inventario)?")) return;
      S = fresh(); save(); render();
    };
  }

  return {
    id: "case-clicker", name: "Case Clicker", desc: "Haz clic, mejora tu granja y abre cajas.",
    icon: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="8" width="18" height="12" rx="2"/><path d="M3 12h18M10 12v3h4v-3M8 8V5.5A1.5 1.5 0 0 1 9.5 4h5A1.5 1.5 0 0 1 16 5.5V8"/></svg>`,
    async mount(host) {
      el = host; S = load(); const me = ++alive;
      el.innerHTML = `<section class="card cc"><div class="empty">Cargando las cajas…</div></section>`;
      try { await loadData(); } catch { if (me === alive) el.innerHTML = `<section class="card cc"><div class="empty">No se pudieron cargar las cajas.</div></section>`; return; }
      if (me !== alive) return;   // te fuiste del juego mientras cargaba
      const away = Math.min(OFFLINE_MAX, Math.max(0, (Date.now() - (S.t || Date.now())) / 1000));
      const off = away * perSec();
      if (off >= .01) earn(off);
      shown = ""; render();
      if (off >= .01) el.querySelector(".cc-won").innerHTML = `<div class="cc-drop off">Mientras no estabas, tus bots ganaron <b>${eur(off)}</b>${away >= OFFLINE_MAX ? " (máximo 2 h)" : ""}.</div>`;
      lastFrame = performance.now();
      tick = setInterval(() => {   // ingresos por segundo (4 veces por segundo para que se vea correr)
        const now = performance.now(), dt = (now - lastFrame) / 1000; lastFrame = now;
        if (perSec()) { earn(perSec() * dt); light(); }
        if (++ticks % 40 === 0) save();   // cada 10 s
      }, 250);
      save();
    },
    unmount() { alive++; clearInterval(tick); clearTimeout(saveT); if (S) save(); spinning = false; },
  };
})());
addEventListener("pagehide", () => { if (location.hash.startsWith("#minijuegos")) Minijuegos.hide(); });
