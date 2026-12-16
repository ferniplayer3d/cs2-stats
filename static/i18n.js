// Idioma de la app (Configuración → Idioma). El código está escrito en español; en inglés se traduce lo que se
// ve en pantalla con el diccionario static/lang/en.json («texto en español»: «texto en inglés»):
// - textos de la página y los que la app va pintando (MutationObserver), title/placeholder/aria-label/alt,
//   lo que se dibuja en un canvas (tarjetas PNG y vídeos) y los avisos de confirm()/alert();
// - las claves con {0}, {1}… son plantillas: «{0} partidas con demo» traduce «12 partidas con demo»;
// - las fechas salen en inglés (en-GB: «5 Dec»); los números siguen con punto en los miles.
// Elementos con translate="no" no se tocan (nombres de jugadores, de skins…).
// Textos nuevos sin traducir: en inglés, I18N.missing() lista los que ha visto en pantalla.
(() => {
  const KEY = "cs2fp.lang", LANGS = { es: "Español", en: "English" };
  let lang = "es";
  try { lang = localStorage.getItem(KEY) || "es"; } catch { }
  const forced = new URLSearchParams(location.search).get("lang");   // ?lang=en: solo esta pestaña, sin guardarlo
  if (forced) lang = forced;
  if (!LANGS[lang]) lang = "es";
  const api = {
    lang, langs: LANGS,
    set(l) { try { localStorage.setItem(KEY, l); } catch { } setTimeout(() => location.reload(), 150); },
    t: s => s, missing: () => [],
  };
  window.I18N = api;
  document.documentElement.lang = lang;
  if (lang === "es") return;

  let dict = {};
  // En el móvil se guarda una copia del diccionario: con el PC apagado (static/sw.js) esta petición no llega
  const movil = !!document.documentElement.dataset.movil, SAVED = "cs2i18n." + lang;
  try {
    const x = new XMLHttpRequest(); x.open("GET", `/static/lang/${lang}.json?t=${Date.now()}`, false); x.send();
    if (x.status === 200) { dict = JSON.parse(x.responseText); if (movil) try { localStorage.setItem(SAVED, x.responseText); } catch { } }
  } catch { }
  if (movil && !Object.keys(dict).length) try { dict = JSON.parse(localStorage.getItem(SAVED) || "{}"); } catch { }

  const norm = s => s.replace(/\s+/g, " ").trim();
  const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const exact = new Map(), pats = [];
  for (const [k0, v] of Object.entries(dict)) {
    const k = norm(k0);
    if (!/\{\d\}/.test(k)) { exact.set(k, v); continue; }
    const parts = k.split(/(\{\d\})/), lit = parts.filter((p, i) => i % 2 === 0).join("");
    const fixed = lit.replace(/\s/g, "");
    pats.push({
      // Dos huecos seguidos («K/D {2}{3}»): el primero se lleva lo que va pegado (si no, saldría vacío)
      re: new RegExp("^" + parts.map((p, i) => i % 2 ? (parts[i + 1] === "" && i + 2 < parts.length ? "([^\\s·]*)" : "(.*?)") : reEsc(p)).join("") + "$", "s"),
      v, key: parts.reduce((a, p, i) => i % 2 === 0 && p.length > a.length ? p : a, ""),
      // Con muy poco texto fijo («{0} de {1}») lo variable no puede llevar palabras sin traducir
      loose: fixed.length < 4,
    });
  }
  pats.sort((a, b) => b.key.length - a.key.length);
  const WORD = /[a-záéíóúñü]{2}/i;
  // ¿Sigue habiendo español? (para no aceptar una plantilla que se ha tragado media frase sin traducir)
  const ES = /[áéíóúñ¿¡]|\b(de|la|el|los|las|en|con|por|para|tus?|una?|que|sin|del|al|se|y|o|es|ya|más|hay|como|cuando|desde|hasta|sobre|ronda|rondas|partidas?|bajas?|muertes?|moriste|ganad[oa]|perdid[oa]|daño|equipo|veces|solo|todo)\b/i;
  const SENT = /(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9])/;
  const cache = new Map(), seen = new Set(), made = new Set();
  let depth = 0;
  function tr(core, split = true) {
    if (exact.has(core)) return exact.get(core);
    const ck = split ? core : "~" + core;
    if (cache.has(ck)) return cache.get(ck);
    if (depth > 6) return null;
    depth++;
    let out = null;
    try {
      for (const p of pats) {
        if (p.key && !core.includes(p.key)) continue;
        const m = p.re.exec(core);
        if (!m) continue;
        let ok = true;
        const g = m.slice(1).map(x => {
          if (!ok) return x;
          const t = T(x);
          if (t !== x) return t;
          if ((p.loose && WORD.test(x)) || ES.test(x) || SENT.test(x.trim())) ok = false;
          return x;
        });
        if (!ok) continue;
        out = p.v.replace(/\{(\d)\}/g, (_, n) => g[+n] ?? "");
        break;
      }
      if (out == null) {
        // Varias frases en un mismo texto: de cada posición, el trozo más largo que tenga traducción
        // (hay claves de varias frases)
        const parts = split ? core.split(SENT) : [core];
        if (parts.length > 1) {
          const res = [];
          let i = 0, hit = false;
          while (i < parts.length) {
            let j = parts.length, r = null;
            for (; j > i; j--) if ((r = tr(parts.slice(i, j).join(" "), false)) != null) break;
            if (r != null) { res.push(r); i = j; hit = true; } else res.push(parts[i++]);
          }
          if (hit) out = res.join(" ");
        }
      }
      if (out == null) {
        // «Texto:» o «Texto…» con la clave sin ese final
        const m = /^(.*?)(\s*[:…]+)$/s.exec(core);
        if (m && m[1] && exact.has(m[1])) out = exact.get(m[1]) + m[2];
      }
    } finally { depth--; }
    if (cache.size > 6000) cache.clear();
    cache.set(ck, out);
    if (out == null && split && ES.test(core) && seen.size < 3000) seen.add(core);
    return out;
  }
  const T = s => {
    if (s == null) return s;
    const str = String(s), core = norm(str);
    if (!core || !/[a-záéíóúñü]/i.test(core) || made.has(core)) return s;
    const out = tr(core);
    if (out == null) return s;
    if (made.size > 20000) made.clear();
    made.add(norm(out));        // lo ya traducido no se vuelve a traducir (la página avisa de nuestros propios cambios)
    const lead = /^\s*/.exec(str)[0], trail = /\s*$/.exec(str)[0];
    return lead + out + trail;
  };
  api.t = T;
  api.missing = () => [...seen].filter(s => tr(s) == null);
  api.done = s => made.has(norm(String(s)));   // ¿es un texto que ya pusimos nosotros en inglés?

  // ---- La página ----
  const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "CODE", "PRE", "NOSCRIPT"]);
  const ATTRS = ["title", "placeholder", "aria-label", "alt"];
  const blocked = el => !el || el.closest?.('[translate="no"], .notranslate');
  function doText(n) {
    const p = n.parentElement;
    if (!p || SKIP.has(p.tagName) || blocked(p)) return;
    const v = n.data, o = T(v);
    if (o !== v) n.data = o;
  }
  function doAttrs(el) {
    if (blocked(el)) return;
    for (const a of ATTRS) {
      const v = el.getAttribute(a);
      if (v) { const o = T(v); if (o !== v) el.setAttribute(a, o); }
    }
  }
  function walk(root) {
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1 || SKIP.has(root.tagName)) return;
    doAttrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }
  new MutationObserver(muts => {
    for (const m of muts) {
      if (m.type === "characterData") doText(m.target);
      else if (m.type === "attributes") doAttrs(m.target);
      else for (const n of m.addedNodes) walk(n);
    }
  }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  if (document.body) walk(document.documentElement);
  else document.addEventListener("DOMContentLoaded", () => walk(document.documentElement));

  // ---- Lo que no pasa por el HTML ----
  for (const f of ["fillText", "strokeText", "measureText"]) {
    const o = CanvasRenderingContext2D.prototype[f];
    CanvasRenderingContext2D.prototype[f] = function (txt, ...a) { return o.call(this, T(txt), ...a); };
    if (window.OffscreenCanvasRenderingContext2D) {
      const o2 = OffscreenCanvasRenderingContext2D.prototype[f];
      OffscreenCanvasRenderingContext2D.prototype[f] = function (txt, ...a) { return o2.call(this, T(txt), ...a); };
    }
  }
  const conf = window.confirm, al = window.alert, pr = window.prompt;
  window.confirm = m => conf.call(window, T(m));
  window.alert = m => al.call(window, T(m));
  window.prompt = (m, d) => pr.call(window, T(m), d);
  const LOC = { en: "en-GB" }[lang];
  for (const f of ["toLocaleDateString", "toLocaleString", "toLocaleTimeString"]) {
    const o = Date.prototype[f];
    Date.prototype[f] = function (loc, opt) { return o.call(this, loc === "es-ES" ? LOC : loc, opt); };
  }
})();
