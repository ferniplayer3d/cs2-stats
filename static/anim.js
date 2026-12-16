// Animaciones de la app. Todo se engancha mirando lo que se pinta (MutationObserver), sin tocar cada pestaña:
// - las cifras cuentan desde 0 al entrar y ruedan del valor viejo al nuevo cuando cambian (filtros, en vivo, Premier)
// - las tarjetas, las filas de partidas y los logros entran en cascada al cambiar de pestaña
// - las barras se llenan, el hexágono de «Tu nivel» crece desde el centro, la gráfica y las flechas se dibujan
// - en vivo, el marcador y las bajas dan un salto con un «+1» que sube
// Apariencia → «Reducir animaciones» (clase rm) o la opción de Windows lo apagan todo.
(() => {
  const RM = () => document.documentElement.classList.contains("rm") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const EASE = "cubic-bezier(.2, .8, .2, 1)", BOUNCE = "cubic-bezier(.32, 1.28, .5, 1)";
  const shown = el => el.isConnected && el.getClientRects().length > 0;
  const anim = (el, k, o) => { try { return el.animate(k, Object.assign({ duration: 450, easing: EASE, fill: "backwards" }, o)); } catch { return null; } };

  // Lo que aparece justo después de cambiar de pestaña (o al abrir la app) entra animado
  let enterUntil = performance.now() + 2500, cascN = 0;
  const entering = () => performance.now() < enterUntil;
  function enter(ms = 1400) {
    enterUntil = performance.now() + ms; cascN = 0;
    if (RM()) return;
    const v = [...document.querySelectorAll('[id^="view"]')].find(e => !e.hidden && shown(e));
    if (!v) return;
    v.querySelectorAll(CASC).forEach(c => { if (shown(c) && !c.closest(".kpi")) cascade(c); });
    v.querySelectorAll(NUM_SEL).forEach(n => num(n, true));
    v.querySelectorAll(BAR_SEL).forEach(b => bar(b, true));
    v.querySelectorAll(".hx-me, .hx-band").forEach(h => hex(h, true));
  }

  // ---------- Cifras que cuentan ----------
  const NUM_SEL = ".kpi .v, .money-row .mv, .prem-badge b, .lg-big b, #live .score, .xp-sum b";
  const memo = new Map();   // último texto de cada cifra (y firmas de barras, flechas…), para animar solo lo que cambia
  const THS = () => window.NUMLOC === "en-US" ? "," : ".";
  const NUM_RE = /\d+(?:[.,  ]\d+)*/g;
  function keyOf(el, sel) {
    const host = el.closest("[id]"), id = host ? host.id : "";
    const box = el.closest(".kpi, .money-row");
    const lab = box ? (box.querySelector(".l, .ml")?.textContent || box.className) : el.className || el.tagName;
    const i = host ? [...host.querySelectorAll(sel)].indexOf(el) : 0;
    return id + "|" + lab + "|" + i;
  }
  // «$1.779.050», «46,0%», «1,09», «18.883» → número, decimales y cómo se escribe
  function parse(txt) {
    const m = txt.match(NUM_RE);
    if (!m || m.length !== 1) return null;
    const tok = m[0], at = txt.indexOf(tok), pre = txt.slice(0, at), post = txt.slice(at + tok.length);
    if (!/^[\s$€+\-−]*$/.test(pre) || !/^[\s%x×]*$/.test(post)) return null;   // solo cifras sueltas, no «15 dic»
    let dec = "", grp = "", seps = tok.match(/[.,  ]/g) || [];
    for (const s of new Set(seps)) {
      const parts = tok.split(s), tail = parts.slice(1);
      const group = tail.every(p => /^\d{3}/.test(p)) && (s !== "." && s !== "," || s === THS() || tail.length > 1);
      if (group) grp = s; else dec = s;
    }
    const clean = tok.split(grp || "\0").join("").replace(dec || "\0", ".");
    const n = parseFloat(clean);
    if (!isFinite(n)) return null;
    const d = dec ? tok.length - tok.lastIndexOf(dec) - 1 : 0;
    return { n, d, dec: dec || (THS() === "," ? "." : ","), grp, pre, post, tok };
  }
  const fmtN = (p, v) => {
    let [i, f] = Math.abs(v).toFixed(p.d).split(".");
    if (p.grp) i = i.replace(/\B(?=(\d{3})+(?!\d))/g, p.grp);
    return i + (f ? p.dec + f : "");
  };
  function textNode(el) {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (/\d/.test(n.nodeValue)) return n;
    return null;
  }
  function roll(el, from, D = 850) {
    const tn = textNode(el); if (!tn) return;
    // Si ya estaba rodando, el valor de verdad es el guardado (no el que se ve a medias)
    const final = tn._final != null ? tn._final : tn.nodeValue, p = parse(final); if (!p || p.n === from) return;
    const t0 = performance.now(); el._roll = t0; tn._final = final;
    const done = () => { if (el._roll === t0) { tn.nodeValue = final; tn._final = null; } };
    setTimeout(done, D + 400);   // por si la ventana está oculta y no hay fotogramas
    const pre = final.slice(0, final.indexOf(p.tok)), post = final.slice(final.indexOf(p.tok) + p.tok.length);
    const step = t => {
      if (el._roll !== t0 || !tn.isConnected) return;
      const k = Math.min(1, (t - t0) / D), e = 1 - Math.pow(1 - k, 3);
      if (k < 1) { tn.nodeValue = pre + fmtN(p, from + (p.n - from) * e) + post; requestAnimationFrame(step); } else done();
    };
    tn.nodeValue = pre + fmtN(p, from) + post;
    requestAnimationFrame(step);
  }
  const bump = el => anim(el, [{ transform: "scale(1)" }, { transform: "scale(1.18)" }, { transform: "scale(1)" }], { duration: 420, easing: "ease-out", fill: "none" });
  // «+1» que sube desde la cifra (bajas en vivo, cambio de Premier)
  function floater(el, diff, cls = "") {
    const r = el.getBoundingClientRect(); if (!r.width) return;
    const f = document.createElement("span");
    f.className = "anim-float " + (diff > 0 ? "up" : "down") + (cls ? " " + cls : "");
    f.textContent = (diff > 0 ? "+" : "−") + Math.abs(diff).toLocaleString(window.NUMLOC || "es-ES");
    f.style.left = r.right + 6 + "px"; f.style.top = r.top + r.height / 2 + "px";
    document.body.appendChild(f);
    const a = anim(f, [{ opacity: 0, transform: "translate(-10px, -50%) scale(.7)" }, { opacity: 1, transform: "translate(0, -60%) scale(1.1)", offset: .25 },
      { opacity: 1, transform: "translate(0, -90%) scale(1)", offset: .7 }, { opacity: 0, transform: "translate(0, -160%) scale(.95)" }], { duration: 1600, easing: "ease-out", fill: "both" });
    if (a) a.onfinish = () => f.remove(); else f.remove();
  }
  const PREM = "cs2fp.premSeen";
  function num(el, fromZero) {
    const sel = NUM_SEL, txt = el.textContent.trim(), k = keyOf(el, sel), isPrem = el.matches(".prem-badge b");
    let old = memo.get(k); memo.set(k, txt);
    if (isPrem && old === undefined) {   // Premier: se compara con lo que viste la última vez que abriste la app
      try { old = localStorage.getItem(PREM) || undefined; localStorage.setItem(PREM, txt); } catch { }
      if (old === txt) old = undefined;
    } else if (isPrem) { try { localStorage.setItem(PREM, txt); } catch { } }
    if (RM() || !shown(el)) return;
    const p = parse(txt);
    if (old === undefined || old === txt) {
      if ((fromZero || entering()) && p && p.n !== 0 && !el.closest("#live")) roll(el, 0, isPrem ? 1100 : 850);
      return;
    }
    const op = parse(old), live = !!el.closest("#live");
    if (p && op) roll(el, op.n, isPrem ? 1300 : live ? 500 : 700);
    if (live || isPrem) {
      bump(el.matches(".score") ? el : el.closest(".kpi, .prem-badge") || el);
      // K / D / A: cuenta la primera cifra (bajas); el marcador y el resto, la diferencia
      const a = (old.match(NUM_RE) || [])[0], b = (txt.match(NUM_RE) || [])[0];
      const lab = el.closest(".kpi")?.querySelector(".l")?.textContent || "";
      if (!/\$|dinero|money/i.test(lab + txt) && a != null && b != null) {
        const pa = parse(a), pb = parse(b), d = pb && pa ? Math.round(pb.n - pa.n) : 0;
        if (d && (isPrem || d > 0)) floater(el, d, isPrem ? "prem" : "");
      }
      if (el.matches(".score")) {   // marcador: la otra cifra también cuenta (ronda perdida)
        const all = (txt.match(NUM_RE) || []).map(Number), was = (old.match(NUM_RE) || []).map(Number);
        if (all[1] > was[1]) el.classList.add("lost"), setTimeout(() => el.classList.remove("lost"), 900);
      }
    }
  }

  // ---------- Tarjetas en cascada ----------
  const CASC = ".card, .lg-card";
  function cascade(el) {
    if (RM() || el._casc && performance.now() - el._casc < 1500) return;
    el._casc = performance.now();
    const i = cascN++; if (i > 18) return;
    const delay = Math.min(i, 10) * 55;
    anim(el, [{ opacity: 0, transform: "translateY(16px) scale(.985)" }, { opacity: 1, transform: "none" }], { duration: 460, delay });
    if (el.matches(".card")) [...el.querySelectorAll(".kpi")].slice(0, 12).forEach((k, j) =>
      anim(k, [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 380, delay: delay + 80 + j * 35 }));
  }

  // ---------- Filas de la lista de partidas ----------
  function rows(table) {
    const host = table.closest("[id]"), trs = [...table.querySelectorAll("tbody tr")];
    if (!trs.length) return;
    const sig = trs.length + "|" + (trs[0].dataset.id || trs[0].textContent.slice(0, 40)), k = "rows|" + (host?.id || "");
    const old = memo.get(k); memo.set(k, sig);
    if (RM() || !shown(table) || (old === sig && !entering())) return;
    trs.slice(0, 16).forEach((tr, i) => {
      anim(tr, [{ opacity: 0, transform: "translateX(-18px)" }, { opacity: 1, transform: "none" }], { duration: 380, delay: 60 + i * 32 });
      const res = tr.querySelector(".res");
      if (res) anim(res, [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], { duration: 420, delay: 200 + i * 32, easing: "ease-out" });
    });
  }

  // ---------- Barras que se llenan ----------
  // Cualquier barra pintada con «width: N%» (nivel, XP, logros, retos, % victorias…), salvo las que ya se mueven solas
  const BAR_SEL = '[style^="width:"]';
  const BAR_SKIP = ".proc-fill, .cs-prog i, .zoom-bar i, .key, .lu-lightbox *";
  function bar(el, fromZero) {
    const m = /^width:\s*([\d.]+)%/.exec(el.getAttribute("style") || "");
    if (!m || el.matches(BAR_SKIP) || +m[1] <= 0) return;
    if (!shown(el) || el.offsetHeight > 22) return;   // solo barras finas, no columnas
    const host = el.closest("[id]"), k = "bar|" + (host?.id || "") + "|" + el.className + "|" + [...(host || document).querySelectorAll(BAR_SEL)].indexOf(el);
    const old = memo.get(k); memo.set(k, m[1]);
    if (RM() || (old === m[1] && !fromZero && !entering())) return;
    const from = old !== undefined && old !== m[1] && !fromZero && !entering() ? old + "%" : "0%";
    anim(el, [{ width: from }, { width: m[1] + "%" }], { duration: 900, delay: 120, easing: EASE });
  }

  // ---------- Hexágono de «Tu nivel» ----------
  function hex(el, fromZero) {
    const k = "hex|" + el.getAttribute("class"), pts = el.getAttribute("points"), old = memo.get(k); memo.set(k, pts);
    if (RM() || !shown(el) || (old === pts && !fromZero && !entering())) return;
    const me = el.classList.contains("hx-me");
    el.style.transformBox = "view-box"; el.style.transformOrigin = "170px 170px";
    anim(el, [{ transform: "scale(0)", opacity: 0 }, { transform: "scale(1)", opacity: 1 }], { duration: me ? 800 : 600, delay: me ? 250 : 0, easing: BOUNCE });
    if (me) el.parentNode.querySelectorAll(".hx-dot").forEach((d, i) =>
      anim(d, [{ opacity: 0, transform: "scale(0)" }, { opacity: 1, transform: "scale(1)" }], { duration: 300, delay: 800 + i * 60 })) ;
  }

  // ---------- Gráfica de evolución (la llama app.js al cambiar de dato o de filtro) ----------
  function chart(el) {
    if (RM()) return;
    el.querySelectorAll("path").forEach(p => {
      const main = p.classList.contains("neon-line");
      let L = 0; try { L = p.getTotalLength(); } catch { }
      if (!L) return;
      const dash = p.getAttribute("stroke-dasharray");
      if (dash) { anim(p, [{ opacity: 0 }, { opacity: 1 }], { duration: 500, delay: 700 }); return; }
      p.style.strokeDasharray = L;
      const a = anim(p, [{ strokeDashoffset: L }, { strokeDashoffset: 0 }], { duration: main ? 1100 : 900, easing: "cubic-bezier(.4, 0, .2, 1)", fill: "both" });
      if (a) a.onfinish = () => { p.style.strokeDasharray = ""; a.cancel(); };
    });
    const dots = [...el.querySelectorAll("circle")], n = dots.length;
    dots.forEach((c, i) => { c.style.transformBox = "fill-box"; c.style.transformOrigin = "center";
      anim(c, [{ opacity: 0, transform: "scale(0)" }, { opacity: 1, transform: "scale(1)" }], { duration: 260, delay: 150 + 950 * i / Math.max(1, n), easing: BOUNCE }); });
  }

  // ---------- Mapas: flechas de «Dónde te matan» y zonas ----------
  function arrows(svg) {
    const ls = [...svg.querySelectorAll(".dz-line")];
    const sig = ls.map(l => l.getAttribute("x1") + "," + l.getAttribute("y1")).sort().join(";"), old = memo.get("dz"); memo.set("dz", sig);
    if (RM() || old === sig || !ls.length) return;
    ls.slice(-60).forEach((l, i) => {
      const L = Math.hypot(l.x2.baseVal.value - l.x1.baseVal.value, l.y2.baseVal.value - l.y1.baseVal.value) || 1;
      l.style.strokeDasharray = L;
      const a = anim(l, [{ strokeDashoffset: L }, { strokeDashoffset: 0 }], { duration: 520, delay: i * 18, easing: "ease-out", fill: "both" });
      if (a) a.onfinish = () => { l.style.strokeDasharray = ""; a.cancel(); };
    });
    svg.querySelectorAll(".dz-them, .dz-you").forEach((c, i) => { c.style.transformBox = "fill-box"; c.style.transformOrigin = "center";
      anim(c, [{ opacity: 0, transform: "scale(0)" }, { opacity: 1, transform: "scale(1)" }], { duration: 300, delay: 150 + Math.min(i, 80) * 9, easing: BOUNCE }); });
  }
  function zones(svg) {
    const zs = [...svg.querySelectorAll(".mp-z")];
    const sig = zs.length + "|" + (zs[0]?.getAttribute("points") || zs[0]?.getAttribute("d") || "").slice(0, 40), old = memo.get("mpz"); memo.set("mpz", sig);
    if (RM() || old === sig || !zs.length) return;
    // De arriba abajo, como un barrido de luz por el mapa
    const ys = zs.map(z => { try { const b = z.getBBox(); return b.y + b.height / 2; } catch { return 0; } });
    const lo = Math.min(...ys), hi = Math.max(...ys) || 1;
    zs.forEach((z, i) => anim(z, [{ offset: .5, fillOpacity: .45, strokeOpacity: 1 }],
      { duration: 700, delay: 100 + 600 * (ys[i] - lo) / Math.max(1, hi - lo), easing: "ease-in-out", fill: "none" }));
  }

  // ---------- Binds: la tecla elegida se hunde y rebota ----------
  function keys(root) {
    const sel = root.querySelector?.(".key.sel");
    const k = sel?.dataset.k || "", old = memo.get("keysel"); memo.set("keysel", k);
    if (!RM() && sel && k !== old) anim(sel, [{ transform: "translateY(0) scale(1)" }, { transform: "translateY(3px) scale(.92)", offset: .3 }, { transform: "translateY(-1px) scale(1.06)", offset: .7 }, { transform: "none" }], { duration: 420, easing: "ease-out", fill: "none" });
    // Acción nueva puesta en una tecla: su texto entra con un salto
    root.querySelectorAll?.(".key").forEach(b => {
      const kk = "ka|" + b.dataset.k, t = b.querySelector(".ka")?.textContent || "", o = memo.get(kk); memo.set(kk, t);
      if (!RM() && o !== undefined && o !== t && t) anim(b.querySelector(".ka"), [{ opacity: 0, transform: "translateY(6px) scale(.8)" }, { opacity: 1, transform: "none" }], { duration: 380, easing: BOUNCE });
    });
  }

  // ---------- Esqueletos al cargar ----------
  const LOADING_RE = /^(Cargando|Calculando|Leyendo|Mirando|Buscando|Juntando|Analizando|Loading|Reading|Looking|Gathering)\b/i;
  function skel(el) { if (el.matches(".empty:not(.loading)") && LOADING_RE.test(el.textContent.trim())) el.classList.add("loading"); }

  // ---------- Todo lo que se pinta pasa por aquí ----------
  function scan(n) {
    if (n.nodeType !== 1 || n.closest?.(".anim-float")) return;
    const all = sel => (n.matches(sel) ? [n] : []).concat([...n.querySelectorAll(sel)]);
    all(".empty").forEach(skel);
    if (RM()) { all(NUM_SEL).forEach(e => memo.set(keyOf(e, NUM_SEL), e.textContent.trim())); return; }
    all(NUM_SEL).forEach(e => num(e, false));
    if (entering()) all(CASC).forEach(c => { if (shown(c)) cascade(c); });
    all("table").forEach(t => { if (t.closest("#matches")) rows(t); });
    all(BAR_SEL).forEach(b => bar(b, false));
    all(".hx-me, .hx-band").forEach(h => hex(h, false));
    if (n.matches("svg") || n.querySelector("svg") || n.closest("svg")) {
      const svgs = n.matches("svg") ? [n] : n.closest("svg") ? [n.closest("svg")] : [...n.querySelectorAll("svg")];
      svgs.forEach(s => { if (s.querySelector(".dz-line")) arrows(s); if (s.querySelector(".mp-z")) zones(s); });
    }
    if (n.matches(".key") || n.querySelector(".key")) keys(n.closest("#viewBinds") || n);
  }
  let queue = new Set(), raf = 0;
  new MutationObserver(ms => {
    for (const m of ms) {
      if (m.type === "attributes") { if (m.target === document.body && m.attributeName === "data-view" && m.oldValue !== document.body.dataset.view) setTimeout(() => enter(), 0); continue; }
      for (const n of m.addedNodes) if (n.nodeType === 1) queue.add(n);
      if (m.target.nodeType === 1 && m.target.matches?.(NUM_SEL) && m.addedNodes.length) queue.add(m.target);
    }
    if (queue.size && !raf) raf = requestAnimationFrame(() => {
      raf = 0; const q = [...queue]; queue = new Set();
      q.filter(n => n.isConnected && !q.some(o => o !== n && o.contains(n))).forEach(scan);
    });
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-view"], attributeOldValue: true });
  // Lo que ya estaba al cargar
  addEventListener("load", () => { document.querySelectorAll(".empty").forEach(skel); setTimeout(() => enter(4000), 60); });

  window.Anim = { chart, entering, bump, floater };
})();
