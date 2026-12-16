// =====================================================================
// Configuración → Apariencia: temas completos, color, fondo (también una imagen tuya), letra, forma, espacio,
// colores del juego, menú, secciones visibles, formato de números, modo streamer y copia del tema.
// El motor (cs2Look) está en index.html para aplicarse antes de pintar; aquí van la página y el modo streamer.
// Usa app.js ($, esc, toast, openSettings, syncAllPills, Panels).
// =====================================================================
const Look = (() => {
  const T = s => window.I18N ? I18N.t(s) : s;
  // Temas completos: cambian solo la apariencia (no tocan menú, secciones, números ni privacidad)
  const PRESETS = [
    { id: "neon", n: "Neón morado", d: "El de siempre", o: { h: 272, s: 100, tint: 100, depth: 0, glow: 100, rk: 100, font: "system", head: "same", card: "solid", bg: "glow", bars: true, theme: "auto" } },
    { id: "night", n: "Medianoche", d: "Azul profundo y cristal", o: { h: 215, s: 92, tint: 85, depth: 0, glow: 70, rk: 120, font: "system", head: "same", card: "glass", bg: "glow", bars: true, theme: "dark" } },
    { id: "tac", n: "Táctico", d: "Verde militar, rejilla y letra de marcador", o: { h: 92, s: 42, tint: 55, depth: 0, glow: 0, rk: 35, font: "bahn", head: "bahncond", card: "solid", bg: "grid", bars: false, theme: "dark" } },
    { id: "major", n: "Major", d: "Dorado de campeonato", o: { h: 43, s: 92, tint: 40, depth: .5, glow: 70, rk: 70, font: "bahn", head: "bahncond", card: "solid", bg: "dots", bars: true, theme: "dark" } },
    { id: "blood", n: "Carmesí", d: "Rojo intenso", o: { h: 352, s: 86, tint: 65, depth: .3, glow: 90, rk: 100, font: "system", head: "black", card: "solid", bg: "glow", bars: true, theme: "dark" } },
    { id: "ice", n: "Hielo", d: "Cian frío y cristal", o: { h: 189, s: 90, tint: 70, depth: 0, glow: 110, rk: 140, font: "system", head: "same", card: "glass", bg: "glow", bars: true, theme: "dark" } },
    { id: "mono", n: "Grafito", d: "Sobrio, sin brillos", o: { h: 228, s: 14, tint: 25, depth: .3, glow: 0, rk: 60, font: "system", head: "same", card: "flat", bg: "plain", bars: false, theme: "dark" } },
    { id: "oled", n: "OLED", d: "Negro puro y contornos", o: { h: 268, s: 95, tint: 30, depth: 1, glow: 55, rk: 90, font: "system", head: "same", card: "outline", bg: "plain", bars: true, theme: "dark" } },
    { id: "day", n: "Día", d: "Claro y limpio", o: { h: 258, s: 80, tint: 60, depth: 0, glow: 0, rk: 110, font: "system", head: "same", card: "solid", bg: "plain", bars: true, theme: "light" } },
  ];
  const LOOK_KEYS = ["h", "s", "tint", "depth", "glow", "rk", "font", "head", "card", "bg", "bars", "theme", "fs", "density", "width", "ct", "t", "wl", "bgOp", "bgBlur", "bgV"];
  const SWATCHES = [["Morado neón", 272, 100], ["Azul eléctrico", 215, 100], ["Cian", 188, 100], ["Verde ácido", 120, 85], ["Dorado", 45, 100], ["Naranja", 24, 100], ["Rojo", 355, 95], ["Rosa", 320, 100], ["Grafito", 230, 12]];
  const FS = [11, 12, 13, 14, 15, 16, 18, 20];
  const FONT_L = [["system", "Segoe UI"], ["bahn", "Bahnschrift"], ["verdana", "Verdana"], ["trebuchet", "Trebuchet"], ["mono", "Consolas"], ["georgia", "Georgia"]];
  const HEAD_L = [["same", "Igual que el texto"], ["bahncond", "Bahnschrift estrecha"], ["black", "Segoe UI Black"], ["mono", "Consolas"]];
  const SAVED = "cs2fp.look.saved";
  let cur = null;

  const rgbHex = (h, s, l) => "#" + cs2Look.hsl(h, s, l).split(" ").map(n => (+n).toString(16).padStart(2, "0")).join("").toUpperCase();
  const hexHS = hx => {   // #rrggbb → tono e intensidad (la luz la pone la app)
    const m = /^#?([0-9a-f]{6})$/i.exec(hx || ""); if (!m) return null;
    const [r, g, b] = [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16) / 255);
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn, l = (mx + mn) / 2;
    let h = 0; if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    const s = d ? d / (1 - Math.abs(2 * l - 1)) : 0;
    return { h: Math.round((h * 60 + 360) % 360), s: Math.round(Math.min(1, s) * 100) };
  };
  const seg = (id, opts, val) => `<div class="seg look-seg" id="${id}">${opts.map(([k, l]) => `<button data-v="${k}"${String(k) === String(val) ? ' class="on"' : ""}>${l}</button>`).join("")}</div>`;
  const sw = (id, on, label) => `<label class="switch"><input type="checkbox" id="${id}"${on ? " checked" : ""}> ${label}</label>`;
  const range = (id, min, max, step, val, unit) => `<div class="look-glow"><input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${val}"><output id="${id}V">${val}${unit}</output></div>`;
  const savedList = () => { try { return JSON.parse(localStorage.getItem(SAVED) || "[]").filter(x => x && x.n && x.o).slice(0, 12); } catch { return []; } };
  const presetCard = (p, saved) => {
    const o = { ...cs2Look.DEF, ...p.o }, dark = o.theme !== "light";
    const t = (o.tint ?? 100) / 100, dp = o.depth || 0;
    const bg = dark ? `rgb(${cs2Look.hsl(o.h, 44 * t, 5 - 3.8 * dp)})` : `rgb(${cs2Look.hsl(o.h, 64 * t, 97)})`;
    const sf = dark ? `rgb(${cs2Look.hsl(o.h, 34 * t, 14 - 4 * dp)})` : `rgb(${cs2Look.hsl(o.h, 62 * t, 94)})`;
    const ac = `rgb(${cs2Look.hsl(o.h, o.s, dark ? 68 : 50)})`;
    return `<button class="lk-theme" data-${saved ? "saved" : "preset"}="${esc(p.id)}" title="${esc(p.d || "")}" style="--tb:${bg};--ts:${sf};--ta:${ac};--tr:${Math.round(8 * (o.rk ?? 100) / 100)}px">
      <span class="lk-th-art"><i></i><i></i><i></i><b></b></span>
      <span class="lk-th-n">${esc(p.n)}</span>${saved ? `<span class="lk-th-x" data-del="${esc(p.id)}" title="${esc(T("Borrar este tema"))}">✕</span>` : ""}</button>`;
  };

  function sectionsByView() {
    const VN = { viewStats: "Estadísticas", viewExtras: "Extras", viewAnalysis: "Análisis", viewReplay: "Replay", viewLineups: "Lineups", viewClips: "Clips", viewNews: "Noticias" };
    const out = Object.fromEntries(Object.values(VN).map(v => [v, []]));   // en el orden del menú
    document.querySelectorAll("details.fold[data-key]").forEach(d => {
      const m = d.closest("main"); const v = VN[m?.id]; if (!v) return;
      const h = d.querySelector("summary h2"); const name = (h?.childNodes[0]?.textContent || h?.textContent || d.dataset.key).trim();
      out[v].push([d.dataset.key, name]);
    });
    Object.keys(out).forEach(k => { if (!out[k].length) delete out[k]; });
    return out;
  }

  function pageHTML() {
    cur = cs2Look.get();
    const o = cur, fi = Math.max(0, FS.indexOf(o.fs)), saved = savedList();
    const tabs = [...document.querySelectorAll(".side-tabs > a[data-view]")].filter(a => a.dataset.view !== "stats")
      .map(a => [a.dataset.view, a.querySelector("span")?.textContent || a.title]);
    const secs = sectionsByView();
    return `
    <div class="item lk-preview-wrap"><b>Vista previa</b>
      <div class="lk-preview" aria-hidden="true">
        <div class="lk-pv-side"><span class="neon">CS2</span><i class="on"></i><i></i><i></i><i></i></div>
        <div class="lk-pv-main">
          <div class="card lk-pv-card">
            <div class="lk-pv-h"><h2>Resumen</h2><span class="chip imp">34 partidas</span><span class="streamer-pill">STREAMER</span></div>
            <div class="kpis"><div class="kpi"><div class="l">Rating</div><div class="v">1,09</div><div class="s">3.0</div></div>
              <div class="kpi"><div class="l">K/D</div><div class="v up">1,12</div><div class="s">9.161 / 8.184</div></div>
              <div class="kpi"><div class="l">ADR</div><div class="v">86,3</div><div class="s">por ronda</div></div></div>
            <div class="lk-pv-row"><span class="btn primary">Botón</span><span class="btn">Otro</span>
              <label class="switch" style="margin:0"><input type="checkbox" checked tabindex="-1"></label>
              <span class="lk-wl W">V</span><span class="lk-wl L">D</span><span class="lk-side ct">CT</span><span class="lk-side t">T</span></div>
          </div>
        </div>
      </div>
    </div>
    <div class="item"><b>Temas</b>
      <div class="lk-themes">${PRESETS.map(p => presetCard(p)).join("")}</div>
      ${saved.length ? `<div class="lk-sub">Tus temas</div><div class="lk-themes">${saved.map(p => presetCard(p, true)).join("")}</div>` : ""}
      <div class="lk-save"><input type="text" id="lkSaveName" maxlength="24" placeholder="${esc(T("Nombre para tu tema"))}" aria-label="${esc(T("Nombre para tu tema"))}"><button class="btn sm" id="lkSave">Guardar como tema</button></div>
      <p class="aim-note">Un tema cambia de golpe el color, el fondo, la letra, las esquinas y el estilo de las tarjetas. Luego puedes retocar cualquier cosa de abajo y guardarlo como tema tuyo.</p>
    </div>
    <div class="item"><b>Color de la app</b>
      <div class="look-row">
        <div class="look-pad" id="lookPad" tabindex="0" role="slider" aria-label="${esc(T("Color de la app: tono (izquierda-derecha) e intensidad (arriba-abajo)"))}"><div class="look-thumb" id="lookThumb"></div></div>
        <div class="look-side">
          <div class="look-presets">${SWATCHES.map(([n, h, s]) => `<button class="look-sw" data-h="${h}" data-s="${s}" title="${n}" aria-label="${n}" style="--c:rgb(${cs2Look.hsl(h, s, 68)})"></button>`).join("")}</div>
          <label class="lk-hex">Código <input type="text" id="lookHexIn" maxlength="7" spellcheck="false" aria-label="${esc(T("Color en hexadecimal"))}"></label>
          <p class="aim-note" style="margin:0">Arrastra el punto: de izquierda a derecha cambias el tono y de arriba abajo la intensidad. También funcionan las flechas del teclado.</p>
        </div>
      </div>
    </div>
    <div class="item"><b>Fondo</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Dibujo</div>${seg("lkBg", [["glow", "Resplandor"], ["plain", "Liso"], ["grid", "Rejilla"], ["dots", "Puntos"], ["image", "Imagen"]], o.bg)}</div>
        <div><div class="lk-sub">Tema</div>${seg("lookTheme", [["auto", "Como Windows"], ["dark", "Oscuro"], ["light", "Claro"]], o.theme)}</div>
        <div><div class="lk-sub">Color del fondo</div>${range("lkTint", 0, 100, 5, o.tint, " %")}<small class="muted">0 %: gris neutro · 100 %: teñido del color de la app</small></div>
        <div><div class="lk-sub">Oscuridad</div>${seg("lkDepth", [["0", "Normal"], ["0.5", "Más oscuro"], ["1", "Negro puro (OLED)"]], String(o.depth))}</div>
      </div>
      <div class="lk-img" id="lkImg"${o.bg === "image" ? "" : " hidden"}>
        <div class="lk-img-row"><button class="btn sm" id="lkImgPick">Elegir imagen…</button><button class="btn ghost sm" id="lkImgDel">Quitar la imagen</button>
          <input type="file" id="lkImgIn" accept="image/jpeg,image/png,image/webp,image/gif" hidden></div>
        <div class="lk-grid2"><div><div class="lk-sub">Visibilidad</div>${range("lkBgOp", 5, 90, 5, o.bgOp, " %")}</div>
          <div><div class="lk-sub">Desenfoque</div>${range("lkBgBlur", 0, 30, 1, o.bgBlur, " px")}</div></div>
        <p class="aim-note">JPG, PNG, WEBP o GIF de hasta 12 MB. Se guarda solo en este PC, en la carpeta de datos de la app.</p>
      </div>
    </div>
    <div class="item"><b>Letra</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Texto</div><select id="lkFont" class="lk-sel">${FONT_L.map(([k, l]) => `<option value="${k}"${o.font === k ? " selected" : ""} style="font-family:${cs2Look.FONTS[k]}">${l}</option>`).join("")}</select></div>
        <div><div class="lk-sub">Títulos</div><select id="lkHead" class="lk-sel">${HEAD_L.map(([k, l]) => `<option value="${k}"${o.head === k ? " selected" : ""}>${T(l)}</option>`).join("")}</select></div>
      </div>
      <div class="lk-sub">Tamaño</div>
      <div class="look-fs">
        <input type="range" id="lookFs" min="0" max="${FS.length - 1}" step="1" value="${fi}" aria-label="${esc(T("Tamaño de la letra"))}">
        <div class="look-ticks">${FS.map((v, i) => `<span class="${i === fi ? "on" : ""}${v === 14 ? " def" : ""}">${v}px</span>`).join("")}</div>
      </div>
      <div class="look-sample">Así se lee el texto: 24 bajas · 1.250 € ganados · rating <span class="up" style="font-weight:700">1,32</span></div>
    </div>
    <div class="item"><b>Forma</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Esquinas</div>${range("lkRk", 0, 200, 10, o.rk, " %")}<small class="muted">0 %: rectas · 100 %: normales · 200 %: muy redondeadas</small></div>
        <div><div class="lk-sub">Brillo neón</div>${range("lookGlow", 0, 200, 10, o.glow, " %")}<small class="muted">0 %: sin resplandores · 200 %: neón a tope</small></div>
        <div><div class="lk-sub">Tarjetas</div>${seg("lkCard", [["solid", "Sólidas"], ["glass", "Cristal"], ["outline", "Contorno"], ["flat", "Planas"]], o.card)}</div>
        <div><div class="lk-sub">Cifras</div>${sw("lkBars", o.bars, T("Barra de color a la izquierda de cada cifra"))}</div>
      </div>
    </div>
    <div class="item"><b>Espacio</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Densidad</div>${seg("lkDensity", [["compact", "Compacta"], ["normal", "Normal"], ["airy", "Amplia"]], o.density)}</div>
        <div><div class="lk-sub">Ancho del contenido</div>${seg("lkWidth", [["normal", "Normal"], ["wide", "Ancho"], ["full", "Toda la pantalla"]], o.width)}</div>
      </div>
      ${sw("lookMotion", o.motion, T("Reducir animaciones: los cambios de pestaña, desplegables y ventanas aparecen al instante"))}
    </div>
    <div class="item"><b>Colores del juego</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Bandos</div><div class="lk-sides">
          <label class="lk-col">CT <input type="color" id="lkCt" value="${esc(o.ct)}"></label>
          <label class="lk-col">T <input type="color" id="lkT" value="${esc(o.t)}"></label>
          <button class="linkbtn" id="lkSidesDef">Los de siempre</button></div></div>
        <div><div class="lk-sub">Victoria y derrota</div>${seg("lkWl", [["classic", "Verde y rojo"], ["cb", "Azul y naranja"], ["cm", "Cian y rosa"]], o.wl)}
          <small class="muted">«Azul y naranja» se distingue bien con daltonismo</small></div>
      </div>
    </div>
    <div class="item"><b>Menú y cabecera</b>
      <div class="lk-grid2">
        <div><div class="lk-sub">Menú lateral</div>${seg("lkSide", [["full", "Completo"], ["mini", "Solo iconos"]], o.side)}</div>
        <div>${sw("lkSideLvl", o.sideLvl, T("Tarjeta de tu nivel en el menú"))}${sw("lkPrem", o.prem, T("Tu Premier en la cabecera"))}</div>
      </div>
      <div class="lk-sub">Pestañas visibles</div>
      <div class="lk-checks" id="lkTabs">${tabs.map(([v, l]) => `<label class="lk-chk"><input type="checkbox" data-tab="${v}"${o.hideTabs.includes(v) ? "" : " checked"}> ${esc(l)}</label>`).join("")}</div>
    </div>
    <div class="item"><b>Secciones visibles</b>
      <p class="aim-note">Quita las que no uses: desaparecen de su pestaña y del menú. Arrastra la cabecera de cualquier sección para cambiar el orden (o enfócala y pulsa Alt+↑ / Alt+↓).</p>
      <div class="lk-secs" id="lkSecs">${Object.entries(secs).map(([v, list]) => `<div class="lk-secg"><div class="lk-sub">${T(v)}</div>
        ${list.map(([k, n]) => `<label class="lk-chk"><input type="checkbox" data-sec="${esc(k)}"${o.hideSec.includes(k) ? "" : " checked"}> ${esc(n)}</label>`).join("")}</div>`).join("")}</div>
      <button class="btn ghost sm" id="panelsReset"${window.Panels && Panels.custom() ? "" : " disabled"}>Volver al orden original</button>
    </div>
    <div class="item"><b>Números</b>
      ${seg("lkNum", [["es", "1.234,5"], ["en", "1,234.5"]], o.num)}
      <p class="aim-note">Separador de miles y decimales en las cifras de la app.</p>
    </div>
    <div class="item"><b>Privacidad</b>
      ${sw("lkStreamer", o.streamer, T("Modo streamer: cambia los nombres de los demás jugadores por alias y difumina sus avatares y perfiles"))}
      <p class="aim-note">Para enseñar la app en directo, en vídeos o en capturas sin mostrar a nadie. Tu nombre se queda. Los clips 2D que crees con él puesto también salen con alias. Lo activas y quitas con Ctrl+K → «Modo streamer».</p>
    </div>
    <div class="item"><b>Copia de tu apariencia</b>
      <div class="lk-img-row"><button class="btn sm" id="lkExport">Copiar al portapapeles</button><button class="btn sm" id="lkImportOpen">Pegar una copia…</button>
        <button class="btn ghost sm" id="lookReset">Restablecer todo</button></div>
      <div class="lk-import" id="lkImport" hidden><textarea id="lkImportTxt" rows="3" spellcheck="false" placeholder='{"h":272,"s":100,…}'></textarea>
        <button class="btn primary sm" id="lkImportGo">Aplicar</button></div>
      <p class="aim-note">La copia es un texto que puedes guardar o pasar a un amigo. «Restablecer todo» vuelve al Neón morado de siempre y enseña todas las pestañas y secciones.</p>
    </div>`;
  }

  function setup() {
    const pad = $("#lookPad"); if (!pad) return;
    cur = cs2Look.get();
    let raf = 0;
    const live = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => cs2Look.apply(cur)); show(); };
    const commit = () => { cs2Look.save(cur); show(); };
    const thumb = $("#lookThumb"), hexIn = $("#lookHexIn");
    function show() {
      thumb.style.left = (cur.h / 360 * 100) + "%"; thumb.style.top = (100 - cur.s) + "%";
      thumb.style.background = `rgb(${cs2Look.hsl(cur.h, cur.s, 68)})`;
      if (document.activeElement !== hexIn) hexIn.value = rgbHex(cur.h, cur.s, 68);
      pad.setAttribute("aria-valuetext", `${cur.h}°, ${cur.s}%`);
      document.querySelectorAll(".look-sw").forEach(b => b.classList.toggle("on", +b.dataset.h === cur.h && +b.dataset.s === cur.s));
    }
    const fromEvent = e => {
      const r = pad.getBoundingClientRect();
      cur.h = Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * 360) % 361;
      cur.s = Math.round(100 - Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) * 100);
      live();
    };
    pad.onpointerdown = e => { pad.setPointerCapture(e.pointerId); pad.classList.add("drag"); fromEvent(e); };
    pad.onpointermove = e => { if (pad.hasPointerCapture(e.pointerId)) fromEvent(e); };
    pad.onpointerup = pad.onpointercancel = () => { if (!pad.classList.contains("drag")) return; pad.classList.remove("drag"); commit(); };
    pad.onkeydown = e => {
      const st = e.shiftKey ? 10 : 2, k = e.key;
      if (k === "ArrowLeft") cur.h = (cur.h - st + 360) % 360; else if (k === "ArrowRight") cur.h = (cur.h + st) % 360;
      else if (k === "ArrowUp") cur.s = Math.min(100, cur.s + st); else if (k === "ArrowDown") cur.s = Math.max(0, cur.s - st);
      else return;
      e.preventDefault(); commit();
    };
    document.querySelectorAll(".look-sw").forEach(b => b.onclick = () => { cur.h = +b.dataset.h; cur.s = +b.dataset.s; commit(); });
    hexIn.onchange = () => { const v = hexHS(hexIn.value.trim()); if (!v) { hexIn.value = rgbHex(cur.h, cur.s, 68); return; } Object.assign(cur, v); commit(); };

    // Segmentos: cada uno guarda una clave
    const segs = { lkBg: "bg", lookTheme: "theme", lkDepth: "depth", lkCard: "card", lkDensity: "density", lkWidth: "width", lkWl: "wl", lkSide: "side", lkNum: "num" };
    Object.entries(segs).forEach(([id, key]) => {
      const el = $("#" + id); if (!el) return;
      el.onclick = e => {
        const b = e.target.closest("button[data-v]"); if (!b) return;
        cur[key] = key === "depth" ? +b.dataset.v : b.dataset.v;
        el.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
        if (key === "bg") { $("#lkImg").hidden = cur.bg !== "image"; if (cur.bg === "image" && !cur.bgV) $("#lkImgPick").click(); }
        commit(); if (typeof syncAllPills === "function") syncAllPills(false);
        if (key === "num") toast(T("Las cifras cambian al recargar cada sección"));
      };
    });
    // Deslizadores: en vivo mientras arrastras, se guarda al soltar
    [["lkTint", "tint", " %"], ["lookGlow", "glow", " %"], ["lkRk", "rk", " %"], ["lkBgOp", "bgOp", " %"], ["lkBgBlur", "bgBlur", " px"]].forEach(([id, key, u]) => {
      const el = $("#" + id); if (!el) return;
      el.oninput = () => { cur[key] = +el.value; $("#" + id + "V").textContent = el.value + u; live(); };
      el.onchange = commit;
    });
    const fs = $("#lookFs");
    fs.oninput = () => { cur.fs = FS[+fs.value]; commit(); document.querySelectorAll(".look-ticks span").forEach((t, i) => t.classList.toggle("on", i === +fs.value)); };
    $("#lkFont").onchange = e => { cur.font = e.target.value; commit(); };
    $("#lkHead").onchange = e => { cur.head = e.target.value; commit(); };
    const chk = (id, key) => { const el = $("#" + id); if (el) el.onchange = () => { cur[key] = el.checked; commit(); }; };
    chk("lookMotion", "motion"); chk("lkBars", "bars"); chk("lkSideLvl", "sideLvl"); chk("lkPrem", "prem"); chk("lkStreamer", "streamer");
    $("#lkCt").oninput = e => { cur.ct = e.target.value; live(); }; $("#lkCt").onchange = commit;
    $("#lkT").oninput = e => { cur.t = e.target.value; live(); }; $("#lkT").onchange = commit;
    $("#lkSidesDef").onclick = () => { cur.ct = cs2Look.DEF.ct; cur.t = cs2Look.DEF.t; $("#lkCt").value = cur.ct; $("#lkT").value = cur.t; commit(); };
    $("#lkTabs").onchange = () => { cur.hideTabs = [...document.querySelectorAll("#lkTabs input:not(:checked)")].map(i => i.dataset.tab); commit(); };
    $("#lkSecs").onchange = () => { cur.hideSec = [...document.querySelectorAll("#lkSecs input:not(:checked)")].map(i => i.dataset.sec); commit(); };
    $("#panelsReset").onclick = e => { Panels.reset(); e.currentTarget.disabled = true; toast(T("Las secciones vuelven a su orden original")); };

    // Imagen de fondo
    const imgIn = $("#lkImgIn");
    $("#lkImgPick").onclick = () => imgIn.click();
    imgIn.onchange = async () => {
      const f = imgIn.files[0]; imgIn.value = ""; if (!f) return;
      const fd = new FormData(); fd.append("file", f);
      const r = await fetch("/api/ui-bg", { method: "POST", body: fd }).then(x => x.json()).catch(() => ({ ok: false, message: T("No se pudo subir la imagen") }));
      if (!r.ok) { toast(T(r.message || "No se pudo subir la imagen"), 5000); return; }
      cur.bg = "image"; cur.bgV = r.v; commit();
      $("#lkBg").querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.v === "image")); $("#lkImg").hidden = false;
      toast(T("Imagen de fondo puesta ✓"));
    };
    $("#lkImgDel").onclick = async () => {
      await fetch("/api/ui-bg", { method: "DELETE" }).catch(() => { });
      cur.bg = "glow"; cur.bgV = ""; commit();
      $("#lkBg").querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.v === "glow")); $("#lkImg").hidden = true;
    };

    // Temas
    const rerender = () => openSettings();   // vuelve a pintar la página (conserva el desplazamiento)
    document.querySelectorAll(".lk-theme").forEach(b => b.onclick = e => {
      if (e.target.closest("[data-del]")) {
        const id = e.target.closest("[data-del]").dataset.del;
        localStorage.setItem(SAVED, JSON.stringify(savedList().filter(x => x.id !== id))); rerender(); return;
      }
      const p = b.dataset.preset ? PRESETS.find(x => x.id === b.dataset.preset) : savedList().find(x => x.id === b.dataset.saved);
      if (!p) return;
      cur = { ...cur, ...(b.dataset.preset ? cs2Look.DEF : {}), ...p.o, hideTabs: cur.hideTabs, hideSec: cur.hideSec, num: cur.num, streamer: cur.streamer, side: cur.side, sideLvl: cur.sideLvl, prem: cur.prem };
      if (b.dataset.preset) cur.fs = cs2Look.get().fs;   // los temas no cambian el tamaño de la letra
      cs2Look.save(cur); toast(T("Tema aplicado: {0}").replace("{0}", T(p.n))); rerender();
    });
    $("#lkSave").onclick = () => {
      const n = $("#lkSaveName").value.trim(); if (!n) { $("#lkSaveName").focus(); return; }
      const o = {}; LOOK_KEYS.forEach(k => { if (k in cur) o[k] = cur[k]; });
      const list = savedList().filter(x => x.n !== n); list.unshift({ id: "u" + Date.now().toString(36), n, d: "", o });
      localStorage.setItem(SAVED, JSON.stringify(list.slice(0, 12))); toast(T("Tema guardado ✓")); rerender();
    };
    // Copia
    $("#lkExport").onclick = async () => {
      const txt = JSON.stringify(cs2Look.get());
      try { await navigator.clipboard.writeText(txt); toast(T("Copiado al portapapeles ✓")); }
      catch { $("#lkImport").hidden = false; $("#lkImportTxt").value = txt; $("#lkImportTxt").select(); }
    };
    $("#lkImportOpen").onclick = () => { $("#lkImport").hidden = false; $("#lkImportTxt").focus(); };
    $("#lkImportGo").onclick = () => {
      let o; try { o = JSON.parse($("#lkImportTxt").value); } catch { o = null; }
      if (!o || typeof o !== "object" || Array.isArray(o)) { toast(T("Ese texto no es una copia de la apariencia"), 4500); return; }
      const clean = {}; Object.keys(cs2Look.DEF).forEach(k => { if (k in o && typeof o[k] === typeof cs2Look.DEF[k]) clean[k] = o[k]; });
      if (Array.isArray(o.hideTabs)) clean.hideTabs = o.hideTabs.filter(x => typeof x === "string").slice(0, 20);
      if (Array.isArray(o.hideSec)) clean.hideSec = o.hideSec.filter(x => typeof x === "string").slice(0, 80);
      cur = { ...cs2Look.DEF, ...clean }; cs2Look.save(cur); toast(T("Apariencia aplicada ✓")); rerender();
    };
    $("#lookReset").onclick = () => {
      cur = { ...cs2Look.DEF }; cs2Look.save(cur);
      if (typeof syncAllPills === "function") syncAllPills(false);
      toast(T("Apariencia restablecida")); rerender();
    };
    show();
  }
  return { pageHTML, setup, PRESETS };
})();

// =====================================================================
// Modo streamer: los nombres de los demás jugadores se cambian por alias estables («Jugador 417») en
// toda la app (texto y títulos) y en el lienzo de la Replay y los clips 2D. El tuyo se queda.
// =====================================================================
const Streamer = (() => {
  let names = null, mine = new Set(), exact = new Map(), re = null, obs = null, loading = null;
  const orig = new Map();              // nodo de texto → texto original (para deshacerlo al apagarlo)
  const origTitle = new Map();
  const on = () => document.documentElement.classList.contains("streamer");
  const alias = n => {
    if (!n || mine.has(n) || !on()) return n;
    let h = 7; for (const c of n) h = (h * 31 + c.codePointAt(0)) >>> 0;
    return (window.I18N && I18N.lang === "en" ? "Player " : "Jugador ") + (100 + h % 900);
  };
  // Palabras de la interfaz o nombres de mapa que no se cambian aunque un jugador se llame así. (Antes se
  // comparaba con MAPS(), que pone en mayúscula la primera letra de cualquier texto: casi todos los
  // nombres pasaban por «palabra de la interfaz» y no se cambiaban fuera de su propia casilla.)
  const MAP_NAMES = new Set(["mirage", "inferno", "dust2", "nuke", "ancient", "anubis", "vertigo", "overpass", "train",
    "cache", "italy", "office", "basalt", "edin", "palais", "whistle", "thera", "mills", "memento", "assembly", "agency"]);
  // Y las palabras que usa la propia app («Flash», «Eco», «Ninja»…), sacadas de las frases del diccionario de
  // traducción (static/lang/en.json, en los dos idiomas): un jugador que se llame así no se cambia (si no, la
  // tecla 7 de Binds pasaría de «Flash» a «Jugador 241»).
  let vocab = new Set();
  const uiWord = n => !!window.I18N && (I18N.t(n) !== n || MAP_NAMES.has(n.toLowerCase().replace(/^(de|cs|ar)_/, ""))
    || vocab.has(n.toLowerCase()));
  async function load() {
    if (names) return;
    if (!loading) loading = Promise.all([
      fetch("/api/streamer-names").then(r => r.json()),
      fetch("/static/lang/en.json").then(r => r.json()).catch(() => ({})),
    ]).then(([d, dict]) => {
      for (const [k, v] of Object.entries(dict)) for (const w of `${k} ${v}`.toLowerCase().split(/[^\p{L}\p{N}]+/u)) if (w.length >= 2) vocab.add(w);
      mine = new Set(d.me || []);
      names = (d.others || []).filter(n => !mine.has(n));
      exact = new Map(names.map(n => [n, uiWord(n) ? "ui" : true]));
      // Dentro de un texto más largo: los de 4 letras o más y los cortos con cifras o símbolos («d9»), que
      // no se confunden con palabras normales
      const long = names.filter(n => (n.length >= 4 || (n.length >= 2 && /[^\p{L}]/u.test(n) && !/^[\d.,%:+-]+[kK]?$|^\dv\d$/.test(n))) && !uiWord(n)).map(n => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
      re = long.length ? new RegExp(`(?<![\\p{L}\\p{N}_])(?:${long.join("|")})(?![\\p{L}\\p{N}_])`, "gu") : null;
    }).catch(() => { names = []; });
    return loading;
  }
  function fixText(node) {
    const v = node.nodeValue; if (!v || !v.trim()) return;
    const t = v.trim();
    let nv = null;
    if (exact.has(t)) { if (exact.get(t) !== "ui") nv = v.replace(t, alias(t)); }
    else if (re) { re.lastIndex = 0; if (re.test(v)) { re.lastIndex = 0; nv = v.replace(re, m => alias(m)); } }
    if (nv != null && nv !== v) { if (!orig.has(node)) orig.set(node, v); node.nodeValue = nv; }
  }
  function fixTitle(el) {
    const v = el.getAttribute("title"); if (!v) return;
    let nv = exact.has(v.trim()) ? (exact.get(v.trim()) === "ui" ? v : alias(v.trim())) : re ? v.replace(re, m => alias(m)) : v;
    if (nv !== v) { if (!origTitle.has(el)) origTitle.set(el, v); el.setAttribute("title", nv); }
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { fixText(root); return; }
    if (root.nodeType !== 1 || root.closest?.("script, style, textarea, input, .no-streamer")) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, { acceptNode: n => n.parentElement?.closest("script, style, textarea, .no-streamer") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    for (let n = w.nextNode(); n; n = w.nextNode()) fixText(n);
    if (root.hasAttribute?.("title")) fixTitle(root);
    root.querySelectorAll?.("[title]").forEach(fixTitle);
  }
  async function start() {
    await load(); if (!on()) return;
    walk(document.body);
    if (!obs) obs = new MutationObserver(ms => {
      if (!on()) return;
      for (const m of ms) {
        if (m.type === "characterData") fixText(m.target);
        else if (m.type === "attributes") fixTitle(m.target);
        else m.addedNodes.forEach(walk);
      }
    });
    obs.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["title"] });
  }
  function stop() {
    obs?.disconnect(); obs = null;
    orig.forEach((v, n) => { if (n.isConnected) n.nodeValue = v; }); orig.clear();
    origTitle.forEach((v, el) => { if (el.isConnected) el.setAttribute("title", v); }); origTitle.clear();
  }
  let was = on();
  window.addEventListener("cs2fp:theme", () => { const now = on(); if (now === was) return; was = now; now ? start() : stop(); });
  if (was) start();
  // La pastilla «STREAMER» de la cabecera lo apaga
  document.addEventListener("click", e => {
    if (!e.target.closest(".top .streamer-pill")) return;
    const o = cs2Look.get(); cs2Look.save({ ...o, streamer: false }); toast(I18N.t("Modo streamer desactivado"));
  });
  return { alias: n => on() ? alias(n) : n, get on() { return on(); } };
})();
window.Look = Look; window.Streamer = Streamer;   // para replay.js y clips.js
