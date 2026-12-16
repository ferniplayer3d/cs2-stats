// CS2 STATS en el móvil: guarda en el móvil lo último que se vio para poder abrirlo con el PC apagado o sin cobertura.
// Con conexión todo viene del PC como siempre (y se guarda una copia). Si el PC no contesta en unos segundos, se
// enseña la copia y la página avisa de cuándo se guardó. Solo lo sirve el servidor del móvil (app.py → /sw.js) y
// el navegador solo lo acepta con candado: el certificado de la app en casa (cs2stats/certs.py) o Tailscale «serve».
"use strict";
const SHELL = "cs2-shell-v1", DATA = "cs2-data-v1";
const MAX_DATA = 3000;         // respuestas de /api/ guardadas como mucho (se tiran las más viejas); una sincronización
                               // completa (static/movil.js) son unas 400-700
const MAX_SIZE = 15e6;         // ni vídeos ni respuestas enormes
const WAIT = 4000;             // si ya hay copia, lo que se espera al PC antes de enseñarla
const DOWN = 20000;            // tras ver que el PC no contesta, durante este rato se enseña la copia sin esperar
let downUntil = 0;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== SHELL && k !== DATA) await caches.delete(k);
  await self.clients.claim();
})()));

const tell = msg => self.clients.matchAll({ includeUncontrolled: true, type: "window" }).then(cs => cs.forEach(c => c.postMessage(msg)));

// La portada se guarda siempre como «/» (da igual el #pestaña)
const keyOf = req => req.mode === "navigate" ? new URL("/", req.url).href : req.url;

const skip = (req, u) => req.method !== "GET" || u.origin !== self.location.origin || req.headers.has("range")
  || u.pathname.startsWith("/m/") || u.pathname.startsWith("/certificado") || u.pathname === "/sw.js"
  || u.pathname.startsWith("/api/movil");   // la lista para sincronizar: siempre del PC (sin PC no se sincroniza)

async function keep(cacheName, key, res) {
  const type = res.headers.get("content-type") || "";
  if (res.status !== 200 || res.type !== "basic" || type.startsWith("video/") || +res.headers.get("content-length") > MAX_SIZE) return;
  const body = await res.blob();
  if (body.size > MAX_SIZE) return;
  const h = new Headers(res.headers);
  h.set("x-cs2-saved", String(Date.now()));
  const cache = await caches.open(cacheName);
  await cache.put(key, new Response(body, { status: 200, statusText: res.statusText, headers: h }));
  if (cacheName === DATA) {
    const ks = await cache.keys();
    for (let i = 0; i < ks.length - MAX_DATA; i++) await cache.delete(ks[i]);
  }
}

function nothingSaved(req, isData) {
  if (isData) return new Response(JSON.stringify({ ok: false, offline: true, message: "Sin conexión con el PC" }),
    { status: 503, headers: { "content-type": "application/json" } });
  if (req.mode !== "navigate") return Response.error();
  return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CS2 STATS</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:#120a1c;color:#ece6f5;font:16px/1.5 system-ui,sans-serif;text-align:center">
<main style="max-width:340px"><h2 style="color:#c58cff">CS2 STATS</h2><p>No llego al PC y en este móvil todavía no hay nada guardado.</p>
<p style="color:#9d90b3">Ábrela una vez con el PC encendido: lo que veas se queda guardado para cuando esté apagado.</p>
<p style="color:#7d7193;font-size:14px">Can't reach the PC and nothing is saved on this phone yet. Open it once with the PC on: what you see is kept for when it's off.</p></main></body>`,
    { status: 503, headers: { "content-type": "text/html; charset=utf-8" } });
}

async function handle(e, req, isData) {
  const name = isData ? DATA : SHELL, key = keyOf(req);
  const net = fetch(req).then(res => {
    if (res.status === 200) {
      downUntil = 0;
      const job = keep(name, key, res.clone()).catch(() => { });
      try { e.waitUntil(job); } catch { }
      if (isData || req.mode === "navigate") tell({ type: "online" });
    }
    return res;
  });
  const saved = await caches.match(key, { cacheName: name });
  // Si otra petición acaba de ver que el PC no contesta, no se le vuelve a esperar en cada archivo
  const down = Date.now() < downUntil;
  if (!saved) {
    const fail = () => { tell({ type: "offline", saved: 0 }); return nothingSaved(req, isData); };
    if (!down) return net.catch(fail);
    try { e.waitUntil(net.catch(() => { })); } catch { }
    return fail();
  }
  const first = down ? null : await Promise.race([net.catch(() => null), new Promise(r => setTimeout(() => r(null), WAIT))]);
  if (first) return first;
  if (!down) downUntil = Date.now() + DOWN;
  try { e.waitUntil(net.catch(() => { })); } catch { }    // si el PC contesta tarde, la copia se actualiza igual
  tell({ type: "offline", saved: +saved.headers.get("x-cs2-saved") || 0 });
  return saved;
}

// La primera vez la página aún no pasaba por aquí: nos manda lo que ya cargó para guardarlo también
self.addEventListener("message", e => {
  if ((e.data || {}).type !== "warm") return;
  e.waitUntil(Promise.all((e.data.urls || []).slice(0, 300).map(async u => {
    try {
      const url = new URL(u, self.location.origin);
      if (url.origin !== self.location.origin || url.pathname === "/sw.js" || url.pathname.startsWith("/m/")) return;
      const isData = url.pathname.startsWith("/api/"), name = isData ? DATA : SHELL;
      const key = url.pathname === "/" ? new URL("/", url).href : url.href;
      if (await caches.match(key, { cacheName: name })) return;
      const res = await fetch(url.href, { credentials: "same-origin" });
      if (res.status === 200) await keep(name, key, res);
    } catch { }
  })));
});

self.addEventListener("fetch", e => {
  const req = e.request, u = new URL(req.url);
  if (skip(req, u)) return;
  e.respondWith(handle(e, req, u.pathname.startsWith("/api/")));
});
