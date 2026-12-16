// =====================================================================
// Callouts: las zonas de cada mapa con el nombre que usan los jugadores (pit, larga, corta, ventana…).
// Las zonas salen del propio CS2 (las mismas que el juego enseña bajo el radar) y están en píxeles del
// radar de 1024. Lo usan la pestaña Mapas, la Replay 2D y los clips.
// =====================================================================
window.Callouts = (() => {
  const KEY = "cs2fp.callouts", cache = new Map(), pending = new Map();

  // Idioma de los nombres: el elegido en Mapas o, si no se ha tocado, el de la app
  const pref = () => { try { const v = localStorage.getItem(KEY); return v === "es" || v === "en" ? v : ""; } catch { return ""; } };
  const lang = () => pref() || (window.I18N && I18N.lang === "en" ? "en" : "es");
  function setLang(l) {
    try { localStorage.setItem(KEY, l); } catch { }
    document.dispatchEvent(new CustomEvent("callouts-lang", { detail: l }));
  }

  const area = h => { let a = 0; for (let i = 0, j = h.length - 1; i < h.length; j = i++) a += (h[j][0] + h[i][0]) * (h[j][1] - h[i][1]); return Math.abs(a / 2); };
  function inside(h, x, y) {
    let c = false;
    for (let i = 0, j = h.length - 1; i < h.length; j = i++) {
      const [xi, yi] = h[i], [xj, yj] = h[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }

  function prep(d) {
    d.parts = [];
    d.byId = {};
    for (const z of d.zones) {
      d.byId[z.id] = d.byId[z.id] || z;
      z.polys.forEach((h, i) => {
        const xs = h.map(p => p[0]), ys = h.map(p => p[1]);
        d.parts.push({ z, h, a: area(h), f: (z.floor || [])[i] || 0, bb: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] });
      });
    }
    return d;
  }

  function get(map) {
    if (!map) return Promise.resolve(null);
    if (cache.has(map)) return Promise.resolve(cache.get(map));
    if (!pending.has(map)) {
      pending.set(map, fetch(`/api/callouts/${encodeURIComponent(map)}`).then(r => r.ok ? r.json() : null).catch(() => null)
        .then(d => { const v = d && d.zones ? prep(d) : null; cache.set(map, v); pending.delete(map); return v; }));
    }
    return pending.get(map);
  }
  // Sin esperar: lo que haya ya cargado (y si no, lo pide para la próxima vez)
  const peek = map => { if (!cache.has(map)) { get(map); return null; } return cache.get(map); };

  // Zona en un punto del radar. Si se solapan (una encima de otra), la de suelo más bajo, que es donde suele
  // estar la gente, y después la más pequeña; fuera de todas, la más cercana a menos de 40 px
  function at(map, x, y, lvl) {
    const d = peek(map); if (!d || x == null || y == null) return null;
    lvl = lvl === "lower" || lvl === true || lvl === 1 ? "lower" : "";
    let best = null;
    for (const p of d.parts) {
      if (p.z.lvl !== lvl || x < p.bb[0] || x > p.bb[2] || y < p.bb[1] || y > p.bb[3]) continue;
      if (inside(p.h, x, y) && (!best || p.f < best.f || (p.f === best.f && p.a < best.a))) best = p;
    }
    if (best) return best.z;
    let near = null, dmin = 40 * 40;
    for (const p of d.parts) {
      if (p.z.lvl !== lvl) continue;
      const dx = Math.max(p.bb[0] - x, 0, x - p.bb[2]), dy = Math.max(p.bb[1] - y, 0, y - p.bb[3]);
      if (dx * dx + dy * dy < dmin) { dmin = dx * dx + dy * dy; near = p.z; }
    }
    return near;
  }

  const name = z => !z ? "" : lang() === "en" ? z.en : z.es;
  const alt = z => !z ? "" : lang() === "en" ? z.es : z.en;
  const nameOf = (map, id) => { const d = peek(map); const z = d && d.byId[id]; return z ? name(z) : ""; };
  const nameAt = (map, x, y, lvl) => name(at(map, x, y, lvl));

  // Contornos y nombres sobre un lienzo de radar (Replay y clips). k: escala de los textos según el zoom.
  function draw(g, map, layer, k, zoom) {
    const d = peek(map); if (!d) return;
    layer = layer || "";
    g.save();
    g.lineJoin = "round";
    g.strokeStyle = "rgba(255,255,255,.2)"; g.lineWidth = 1.2 * k;
    g.setLineDash([5 * k, 4 * k]);
    for (const p of d.parts) {
      if (p.z.lvl !== layer) continue;
      g.beginPath(); p.h.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); g.stroke();
    }
    g.setLineDash([]);
    g.textAlign = "center"; g.textBaseline = "middle";
    const placed = [];
    const zs = d.zones.filter(z => z.lvl === layer).sort((a, b) => (b.key - a.key) || (b.area - a.area));
    for (const z of zs) {
      const fs = (z.key ? 13 : 11) * k, t = name(z);
      if (!z.key && z.area * zoom * zoom < 1400) continue;      // zonas pequeñas: solo al acercarse
      g.font = `${z.key ? 800 : 700} ${fs}px system-ui, "Segoe UI", sans-serif`;
      const w = g.measureText(t).width + 8 * k, h = fs + 5 * k, [x, y] = z.label;
      const box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
      if (placed.some(b => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
      placed.push(box);
      g.fillStyle = "rgba(11,7,18,.62)";
      g.beginPath(); g.roundRect ? g.roundRect(box[0], box[1], w, h, 4 * k) : g.rect(box[0], box[1], w, h); g.fill();
      g.fillStyle = z.key ? "rgba(255,255,255,.95)" : "rgba(235,228,245,.82)";
      g.fillText(t, x, y + 0.5 * k);
    }
    g.restore();
  }

  return { get, peek, at, name, alt, nameOf, nameAt, draw, inside, lang, pref, setLang };
})();
