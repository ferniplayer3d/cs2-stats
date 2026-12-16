"use strict";
// =====================================================================
// Binds (menú lateral → Binds): Teclas y Miras.
// - Teclas: un teclado y un ratón con lo que hace cada tecla en tu CS2 (por defecto y lo que tú cambiaste, leído
//   de tu configuración: cs2stats/binds.py). Eliges una tecla, le pones una acción (compras con los precios de tu
//   CS2, granadas, comunicación, práctica…) y la app te da la línea para pegar en la consola: CS2 la guarda sola.
//   Avisa de los binds que Valve bloquea en partidas oficiales (varias acciones de movimiento o disparo a la vez).
// - Miras: la mira de cada jugador sale de las demos (cs2stats/miras.py). Aquí se lee el código y se dibuja.
// Usa $, api, esc, toast de app.js.
// =====================================================================
(() => {
  const nf = v => Number(v).toLocaleString(window.NUMLOC || "es-ES");
  const money = v => "$" + nf(v);
  const EN = () => window.I18N && I18N.lang === "en";
  const L = (es, en) => EN() ? en : es;                       // frases con datos dentro: enteras en cada idioma
  const tx = v => (window.I18N && I18N.t ? I18N.t(v) : v);      // nombres sueltos (acciones, objetos) por el diccionario
  const sdate = s => s ? new Date(s).toLocaleDateString(EN() ? "en-GB" : "es-ES", { day: "numeric", month: "short", year: "numeric" }) : "";

  function copy(text, msg) {
    const ok = () => toast(msg || "Copiado");
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(ok, () => fallback());
    fallback();
    function fallback() {
      const ta = document.createElement("textarea");
      ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); ok(); } catch { toast("No se pudo copiar: selecciónalo a mano"); }
      ta.remove();
    }
  }

  // ================================================================== TECLAS
  // Teclado: [nombre en CS2, ancho, etiqueta]  (x = hueco). Los nombres son los de CS2 (por posición, como un teclado
  // de EE. UU.); en español se enseña lo que pone en tu tecla.
  const ES_GLYPH = { "`": "º", "-": "'", "=": "¡", "[": "`", "]": "+", "SEMICOLON": "ñ", "'": "´", "\\": "ç", "/": "-" };
  const LBL = { ESCAPE: "Esc", BACKSPACE: "⌫", TAB: "Tab", CAPSLOCK: "Bloq", ENTER: "Intro", SHIFT: "Mayús", RSHIFT: "Mayús",
    CTRL: "Ctrl", RCTRL: "Ctrl", ALT: "Alt", RALT: "AltGr", LWIN: "Win", RWIN: "Win", APP: "Menú", SPACE: "Espacio",
    INS: "Insert", HOME: "Inicio", PGUP: "RePág", DEL: "Supr", END: "Fin", PGDN: "AvPág", UPARROW: "↑", DOWNARROW: "↓",
    LEFTARROW: "←", RIGHTARROW: "→", NUMLOCK: "Num", KP_DIVIDE: "/", KP_MULTIPLY: "*", KP_MINUS: "-", KP_PLUS: "+",
    KP_ENTER: "Intro", KP_DEL: ",", SCROLLLOCK: "Bloq Despl", PAUSE: "Pausa", SEMICOLON: ";" };
  for (let i = 0; i <= 9; i++) LBL["KP_" + i] = String(i);
  const LBL_EN = { BACKSPACE: "⌫", CAPSLOCK: "Caps", ENTER: "Enter", SHIFT: "Shift", RSHIFT: "Shift", RALT: "AltGr", APP: "Menu",
    SPACE: "Space", INS: "Ins", HOME: "Home", PGUP: "PgUp", DEL: "Del", END: "End", PGDN: "PgDn", KP_ENTER: "Enter", KP_DEL: ".",
    SCROLLLOCK: "Scroll Lock", PAUSE: "Pause" };
  const ROWS = [
    [["ESCAPE", 1], ["x", 1], ...["F1", "F2", "F3", "F4"].map(k => [k, 1]), ["x", .5], ...["F5", "F6", "F7", "F8"].map(k => [k, 1]), ["x", .5], ...["F9", "F10", "F11", "F12"].map(k => [k, 1])],
    [["`", 1], ..."1234567890".split("").map(k => [k, 1]), ["-", 1], ["=", 1], ["BACKSPACE", 2]],
    [["TAB", 1.5], ..."qwertyuiop".split("").map(k => [k, 1]), ["[", 1], ["]", 1], ["\\", 1.5]],
    [["CAPSLOCK", 1.75], ..."asdfghjkl".split("").map(k => [k, 1]), ["SEMICOLON", 1], ["'", 1], ["ENTER", 2.25]],
    [["SHIFT", 2.25], ..."zxcvbnm".split("").map(k => [k, 1]), [",", 1], [".", 1], ["/", 1], ["RSHIFT", 2.75]],
    [["CTRL", 1.25], ["LWIN", 1.25], ["ALT", 1.25], ["SPACE", 6.25], ["RALT", 1.25], ["RWIN", 1.25], ["APP", 1.25], ["RCTRL", 1.25]],
  ];
  // Bloque de flechas y teclado numérico: [nombre, x, y, ancho, alto] en unidades de tecla
  const NAV = [["SCROLLLOCK", 16.25, 0], ["PAUSE", 17.25, 0],
    ["INS", 15.25, 1.25], ["HOME", 16.25, 1.25], ["PGUP", 17.25, 1.25], ["DEL", 15.25, 2.25], ["END", 16.25, 2.25], ["PGDN", 17.25, 2.25],
    ["UPARROW", 16.25, 4.25], ["LEFTARROW", 15.25, 5.25], ["DOWNARROW", 16.25, 5.25], ["RIGHTARROW", 17.25, 5.25],
    ["NUMLOCK", 18.75, 1.25], ["KP_DIVIDE", 19.75, 1.25], ["KP_MULTIPLY", 20.75, 1.25], ["KP_MINUS", 21.75, 1.25],
    ["KP_7", 18.75, 2.25], ["KP_8", 19.75, 2.25], ["KP_9", 20.75, 2.25], ["KP_PLUS", 21.75, 2.25, 1, 2],
    ["KP_4", 18.75, 3.25], ["KP_5", 19.75, 3.25], ["KP_6", 20.75, 3.25],
    ["KP_1", 18.75, 4.25], ["KP_2", 19.75, 4.25], ["KP_3", 20.75, 4.25], ["KP_ENTER", 21.75, 4.25, 1, 2],
    ["KP_0", 18.75, 5.25, 2], ["KP_DEL", 20.75, 5.25]];
  const KB_W = 22.75, KB_H = 6.25;
  const MOUSE = ["MOUSE1", "MOUSE2", "MOUSE3", "MWHEELUP", "MWHEELDOWN", "MOUSE4", "MOUSE5"];
  const MOUSE_LBL = { MOUSE1: "Clic izquierdo", MOUSE2: "Clic derecho", MOUSE3: "Clic de la rueda", MWHEELUP: "Rueda arriba",
    MWHEELDOWN: "Rueda abajo", MOUSE4: "Botón lateral 4", MOUSE5: "Botón lateral 5" };
  // KeyboardEvent.code → nombre en CS2
  const CODE = { Escape: "ESCAPE", Backquote: "`", Minus: "-", Equal: "=", Backspace: "BACKSPACE", Tab: "TAB", BracketLeft: "[",
    BracketRight: "]", Backslash: "\\", CapsLock: "CAPSLOCK", Semicolon: "SEMICOLON", Quote: "'", Enter: "ENTER", ShiftLeft: "SHIFT",
    ShiftRight: "RSHIFT", ControlLeft: "CTRL", ControlRight: "RCTRL", AltLeft: "ALT", AltRight: "RALT", MetaLeft: "LWIN",
    MetaRight: "RWIN", ContextMenu: "APP", Space: "SPACE", Comma: ",", Period: ".", Slash: "/", Insert: "INS", Home: "HOME",
    PageUp: "PGUP", Delete: "DEL", End: "END", PageDown: "PGDN", ArrowUp: "UPARROW", ArrowDown: "DOWNARROW", ArrowLeft: "LEFTARROW",
    ArrowRight: "RIGHTARROW", NumLock: "NUMLOCK", NumpadDivide: "KP_DIVIDE", NumpadMultiply: "KP_MULTIPLY", NumpadSubtract: "KP_MINUS",
    NumpadAdd: "KP_PLUS", NumpadEnter: "KP_ENTER", NumpadDecimal: "KP_DEL", ScrollLock: "SCROLLLOCK", Pause: "PAUSE" };

  // Acciones: [comando, nombre, nombre corto para la tecla]. «prac» = solo en tu servidor (sv_cheats 1)
  const CATS = [
    ["nades", "Granadas"], ["weap", "Armas"], ["buy", "Compras"], ["move", "Movimiento"], ["comm", "Comunicación"],
    ["util", "Utilidad"], ["prac", "Práctica"], ["free", "Escribir"]];
  const ACT = {
    nades: [["slot6", "Granada HE", "HE"], ["slot7", "Flash", "Flash"], ["slot8", "Humo", "Humo"], ["slot9", "Señuelo", "Señuelo"],
      ["slot10", "Molotov / incendiaria", "Molotov"], ["slot11", "Zeus x27", "Zeus"], ["slot12", "Inyección de vida", "Vida"], ["slot4", "Granadas (una tras otra)", "Granadas"]],
    weap: [["slot1", "Arma principal", "Principal"], ["slot2", "Pistola", "Pistola"], ["slot3", "Cuchillo", "Cuchillo"], ["slot5", "Bomba", "Bomba"],
      ["lastinv", "Arma anterior (cambio rápido)", "Anterior"], ["invnext", "Siguiente arma", "Sig. arma"], ["invprev", "Arma anterior de la lista", "Ant. arma"],
      ["drop", "Tirar el arma", "Tirar"], ["+reload", "Recargar", "Recargar"], ["+lookatweapon", "Inspeccionar el arma", "Inspeccionar"],
      ["switchhands", "Cambiar de mano", "Mano"], ["+attack", "Disparar", "Disparar"], ["+attack2", "Disparo secundario / mira", "Apuntar"]],
    buy: [["buymenu", "Menú de compra", "Compra"], ["autobuy", "Compra automática", "Autobuy"], ["rebuy", "Repetir la última compra", "Rebuy"],
      ["sellbackall", "Devolver todo lo comprado", "Devolver"]],
    move: [["+jump", "Saltar", "Saltar"], ["+duck", "Agacharse", "Agachar"], ["+sprint", "Andar en silencio", "Andar"], ["+forward", "Adelante", "↑"],
      ["+back", "Atrás", "↓"], ["+left", "Izquierda", "←"], ["+right", "Derecha", "→"], ["+use", "Usar (desactivar, puertas)", "Usar"]],
    comm: [["+voicerecord", "Hablar (mantener)", "Hablar"], ["voice_modenable_toggle", "Micrófono abierto: activar / desactivar", "Micro"],
      ["clutch_mode_toggle", "Modo clutch: silenciar a tu equipo", "Clutch"], ["player_ping", "Marcar en el mapa (ping)", "Ping"],
      ["+radialradio", "Radio rápida", "Radio"], ["+radialradio2", "Radio rápida 2", "Radio 2"], ["messagemode", "Chat de todos", "Chat"],
      ["messagemode2", "Chat de equipo", "Chat eq."], ["+spray_menu", "Grafitis", "Grafiti"]],
    util: [["+showscores", "Marcador (y dinero del equipo)", "Marcador"], ["toggleconsole", "Abrir la consola", "Consola"],
      ["toggle volume 0 1", "Silenciar el juego / volver a oír", "Volumen"], ["r_cleardecals", "Borrar marcas de balas y sangre", "Limpiar"],
      ["toggle cl_radar_scale 0.3 0.7", "Zoom del radar (alejar / acercar)", "Radar"], ["toggle crosshair 0 1", "Esconder / enseñar la mira", "Ver mira"],
      ["toggle cl_showfps 0 1", "Enseñar los FPS", "FPS"], ["jpeg", "Captura de pantalla", "Captura"], ["teammenu", "Elegir equipo", "Equipo"],
      ["show_loadout_toggle", "Ver tu equipamiento", "Equipam."]],
    prac: [["noclip", "Volar (noclip)", "Volar"], ["sv_rethrow_last_grenade", "Repetir la última granada", "Repetir"],
      ["toggle sv_grenade_trajectory_prac_pipreview 0 1", "Ver dónde caerá la granada", "Trayect."], ["toggle sv_showimpacts 0 1", "Ver los impactos de bala", "Impactos"],
      ["god", "Inmortal", "God"], ["bot_place", "Poner un bot donde miras", "Bot"], ["mp_restartgame 1", "Reiniciar la partida", "Reiniciar"],
      ["endround", "Terminar la ronda", "Fin ronda"], ["bot_kick", "Echar a los bots", "Sin bots"]],
  };
  const ACT_ALL = Object.values(ACT).flat();
  const PRAC = new Set(ACT.prac.map(a => a[0]));
  // Las «acciones» que Valve no deja juntar en una tecla en partidas oficiales (desde el 19 ago 2024)
  const ACTIONS = new Set(["attack", "attack2", "jump", "duck", "forward", "back", "left", "right", "moveleft", "moveright", "sprint", "speed", "use", "reload", "lookatweapon"]);

  const PACKS = [
    { id: "nades", name: "Granadas en Z, X, C y V", desc: "Flash, humo, HE y molotov a un dedo del WASD (como muchos pros).",
      binds: { z: "slot7", x: "slot8", c: "slot6", v: "slot10" } },
    { id: "wheel", name: "Saltar con la rueda", desc: "Rueda abajo salta: más fácil encadenar saltos. Es una sola acción: vale en oficiales.",
      binds: { MWHEELDOWN: "+jump" } },
    { id: "buy", name: "Compras en el teclado numérico", desc: "Rifle, AWP, chaleco, kit y granadas con una tecla. Solo compra lo que lleves en tu equipamiento.",
      binds: { KP_1: "buy ak47; buy m4a1_silencer", KP_2: "buy awp", KP_3: "buy vesthelm", KP_4: "buy defuser",
               KP_5: "buy smokegrenade", KP_6: "buy flashbang", KP_7: "buy molotov; buy incgrenade", KP_8: "buy hegrenade", KP_9: "buy deagle" } },
    { id: "comm", name: "Micro y modo clutch", desc: "Botón 5: micrófono abierto sí/no. M: silenciar a tu equipo para el clutch.",
      binds: { MOUSE5: "voice_modenable_toggle", m: "clutch_mode_toggle" } },
  ];

  const B = { st: null, items: null, sel: null, cat: "nades", buy: [], free: "", say: "", capture: false, q: "", inited: false, saveT: null };

  function splitCmds(cmd) {
    const out = []; let cur = "", q = false;
    for (const ch of String(cmd || "")) {
      if (ch === '"') q = !q;
      if (ch === ";" && !q) { if (cur.trim()) out.push(cur.trim()); cur = ""; } else cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  }
  // ¿Lo bloquea Valve en oficiales? Varias acciones de movimiento o disparo en la misma tecla
  function legality(cmd) {
    const acts = new Set();
    for (const c of splitCmds(cmd)) {
      const w = c.split(/\s+/)[0].toLowerCase();
      if (/^[+-]/.test(w) && ACTIONS.has(w.slice(1))) acts.add(w.slice(1));
    }
    const parts = splitCmds(cmd);
    if (acts.size > 1) return { bad: true, why: L("Bloqueado en partidas oficiales: CS2 no deja que una tecla haga dos acciones de movimiento o disparo a la vez (", "Blocked in official matches: CS2 doesn't let one key do two movement or shooting actions at once (") + [...acts].join(" + ") + ")." };
    if (parts.some(c => PRAC.has(c.split(/\s+/)[0]) || /^(sv_|mp_|bot_|god|noclip|endround)/.test(c))) return { prac: true, why: L("Solo funciona en tu propio servidor con sv_cheats 1 (en partidas oficiales no hace nada).", "Only works on your own server with sv_cheats 1 (it does nothing in official matches).") };
    return { ok: true };
  }
  const itemBy = buy => (B.items || []).find(i => i.buy === buy);
  function describe(cmd) {
    if (cmd == null) return { short: "", long: "" };
    if (cmd === "<unbound>" || cmd === "") return { short: "—", long: L("Sin nada", "Nothing") };
    const a = ACT_ALL.find(x => x[0] === cmd);
    if (a) return { short: tx(a[2]), long: tx(a[1]) };
    const parts = splitCmds(cmd);
    if (parts.length && parts.every(p => /^buy\s+\w+$/.test(p))) {
      const names = parts.map(p => { const it = itemBy(p.split(/\s+/)[1]); return it ? tx(it.name) : p.split(/\s+/)[1]; });
      return { short: names.length > 1 ? names.slice(0, 2).map(n => n.split(" ")[0]).join("/") : names[0], long: L("Comprar ", "Buy ") + names.join(" + ") };
    }
    const m = /^(say|say_team)\s+(.+)$/.exec(cmd);
    if (m) return { short: m[1] === "say" ? "Chat" : tx("Chat eq."), long: (m[1] === "say" ? L("Escribir a todos: ", "Say to all: ") : L("Escribir al equipo: ", "Say to team: ")) + m[2] };
    return { short: cmd.length > 9 ? cmd.slice(0, 8) + "…" : cmd, long: cmd };
  }
  const def = k => (B.st?.defaults || {})[k];
  const cur = k => { const c = B.st?.current || {}; return k in c ? c[k] : def(k); };
  const plan = () => B.st?.plan?.binds || {};
  const eff = k => k in plan() ? plan()[k] : cur(k);
  const kindOf = k => k in plan() ? "new" : (B.st?.current && k in B.st.current && B.st.current[k] !== def(k)) ? "mine" : def(k) ? "def" : "";
  const MOUSE_SHORT = { MOUSE1: "Izquierdo", MOUSE2: "Derecho", MOUSE3: "Rueda", MWHEELUP: "▲", MWHEELDOWN: "▼", MOUSE4: "Botón 4", MOUSE5: "Botón 5" };
  const keyLabel = k => (!EN() && ES_GLYPH[k]) || (EN() && LBL_EN[k]) || LBL[k] || (MOUSE_LBL[k] && tx(MOUSE_LBL[k])) || (k.length === 1 ? k.toUpperCase() : k);
  const capLabel = k => (MOUSE_SHORT[k] && tx(MOUSE_SHORT[k])) || keyLabel(k);
  // Nombre para frases: «Num 1» en vez de «1» para el teclado numérico
  const keyName = k => /^KP_/.test(k) ? (EN() ? "Numpad " : "Num ") + keyLabel(k) : /^(RSHIFT|RCTRL)$/.test(k) ? keyLabel(k) + (EN() ? " (right)" : " derecha") : keyLabel(k);

  async function loadKeys() {
    const box = $("#bdKeys");
    try {
      const [st, eco] = await Promise.all([api("/api/binds"), api("/api/economia").catch(() => ({ items: [] }))]);
      B.st = st; B.items = eco.items || [];
    } catch { box.innerHTML = `<div class="empty">No se pudieron leer tus binds.</div>`; return; }
    if (!B.inited) {
      B.inited = true;
      box.innerHTML = `
        <div class="bd-bar">
          <div class="bd-legend"><span class="k-def">Por defecto</span><span class="k-mine">Tuyo</span><span class="k-new">Nuevo</span><span class="k-bad">Bloqueado en oficiales</span></div>
          <input id="bdSearch" class="bd-search" type="search" placeholder="Buscar tecla o acción (p. ej. flash, saltar, F)" aria-label="Buscar tecla o acción">
          <button class="btn sm" id="bdCapture" type="button">Pulsa una tecla</button>
        </div>
        <div class="bd-src" id="bdSrc"></div>
        <div class="bd-board"><div class="kb" id="bdKb" style="aspect-ratio:${KB_W}/${KB_H * 1.18}"></div>
          <div class="ms" id="bdMouse" aria-label="Ratón"></div></div>
        <div class="bd-grid"><div class="bd-edit" id="bdEdit"></div><div class="bd-out" id="bdOut"></div></div>
        <div class="bd-packs"><h3>Packs rápidos</h3><div id="bdPacks" class="bd-pack-list"></div></div>`;
      bindKeysUI();
    }
    renderSrc(); renderBoard(); renderEdit(); renderOut(); renderPacks();
  }

  function renderSrc() {
    const st = B.st;
    $("#bdSrc").innerHTML = st.found
      ? L(`Leído de tu CS2: los binds que has cambiado salen en <b>morado</b> (${Object.keys(st.current || {}).length} distintos de los de por defecto).`,
          `Read from your CS2: the binds you changed show in <b>purple</b> (${Object.keys(st.current || {}).length} different from the defaults).`)
      : L("No se encontró tu configuración de CS2 en este PC: se enseñan los binds por defecto.", "Your CS2 settings weren't found on this PC: showing the default binds.");
  }

  function keyBtn(k, style) {
    const kind = kindOf(k), e = eff(k), d = describe(e), lg = e && e !== "<unbound>" ? legality(e) : {};
    const hit = B.q && (k.toLowerCase() === B.q || keyLabel(k).toLowerCase() === B.q || (d.long || "").toLowerCase().includes(B.q) || (e || "").toLowerCase().includes(B.q));
    const hint = !EN() && ES_GLYPH[k] ? `<i>${esc(k === "SEMICOLON" ? ";" : k)}</i>` : "";
    return `<button type="button" class="key ${kind ? "k-" + kind : ""}${lg.bad ? " k-bad" : ""}${B.sel === k ? " sel" : ""}${hit ? " hit" : ""}${B.q && !hit ? " dim" : ""}"
      data-k="${esc(k)}" style="${style}" translate="no" title="${esc(keyLabel(k) + (d.long ? " · " + d.long : ""))}">
      <span class="kl">${esc(capLabel(k))}${hint}</span>${d.short && d.short !== "—" ? `<span class="ka">${esc(d.short)}</span>` : ""}</button>`;
  }
  function renderBoard() {
    const u = 100 / KB_W, v = 100 / KB_H;
    let html = "";
    ROWS.forEach((row, ri) => {
      let x = 0; const y = ri === 0 ? 0 : ri + .25;
      row.forEach(([k, w]) => {
        if (k !== "x") html += keyBtn(k, `left:${x * u}%;top:${y * v}%;width:calc(${w * u}% - 3px);height:calc(${v}% - 3px)`);
        x += w;
      });
    });
    NAV.forEach(([k, x, y, w = 1, h = 1]) => { html += keyBtn(k, `left:${x * u}%;top:${y * v}%;width:calc(${w * u}% - 3px);height:calc(${h * v}% - 3px)`); });
    $("#bdKb").innerHTML = html;
    $("#bdMouse").innerHTML = `<div class="ms-body">
        <div class="ms-top">${keyBtn("MOUSE1", "")}${`<div class="ms-wheel">${keyBtn("MWHEELUP", "")}${keyBtn("MOUSE3", "")}${keyBtn("MWHEELDOWN", "")}</div>`}${keyBtn("MOUSE2", "")}</div>
        <div class="ms-side">${keyBtn("MOUSE5", "")}${keyBtn("MOUSE4", "")}</div></div>`;
  }

  function editorBody() {
    const c = B.cat;
    if (c === "buy") {
      const groups = [["rifle", "Rifles"], ["sniper", "Francotirador"], ["smg", "Subfusiles"], ["heavy", "Pesadas"], ["pistol", "Pistolas"], ["gear", "Equipo"], ["grenade", "Granadas"]];
      const total = side => B.buy.reduce((a, b) => { const it = itemBy(b); return a + (it && (!it.side || it.side === side) ? it.price : 0); }, 0);
      return `<div class="bd-acts">${ACT.buy.map(a => `<button type="button" class="chip${eff(B.sel) === a[0] ? " on" : ""}" data-cmd="${esc(a[0])}">${esc(tx(a[1]))}</button>`).join("")}</div>
        <p class="bd-note">O elige qué comprar con una sola tecla (en orden). Solo se compra lo que lleves en tu equipamiento; lo del otro bando no hace nada, así que puedes poner AK-47 y M4A1-S en la misma tecla.</p>
        <div class="bd-buy">${groups.map(([g, gn]) => `<div class="bd-bg"><b>${gn}</b>${B.items.filter(i => i.cat === g).map(i => `
          <label class="bd-it${B.buy.includes(i.buy) ? " on" : ""}"><input type="checkbox" data-buy="${esc(i.buy)}"${B.buy.includes(i.buy) ? " checked" : ""}>
            <span>${esc(tx(i.name))}</span>${i.side ? `<em class="sd sd-${i.side.toLowerCase()}">${i.side}</em>` : ""}<small>${money(i.price)}</small></label>`).join("")}</div>`).join("")}</div>
        ${B.buy.length ? `<div class="bd-total">${L(`Con esta tecla gastas <b>${money(total("T"))}</b> de T y <b>${money(total("CT"))}</b> de CT`, `This key spends <b>${money(total("T"))}</b> as T and <b>${money(total("CT"))}</b> as CT`)} · <button type="button" class="link" id="bdBuyClear">Quitar todo</button></div>` : ""}`;
    }
    if (c === "free") {
      return `<label class="bd-field">Escribir un mensaje en el chat<span class="bd-row"><input id="bdSay" maxlength="120" value="${esc(B.say)}" placeholder="gg wp">
          <button type="button" class="btn sm" data-say="say">A todos</button><button type="button" class="btn sm" data-say="say_team">Al equipo</button></span></label>
        <label class="bd-field">O cualquier comando de la consola (varios separados con ;)<span class="bd-row"><input id="bdFree" maxlength="380" value="${esc(B.free)}" placeholder="toggle volume 0 0.5" spellcheck="false">
          <button type="button" class="btn sm" id="bdFreeSet">Usar</button></span></label>`;
    }
    const list = ACT[c] || [];
    return `<div class="bd-acts">${list.map(a => `<button type="button" class="chip${eff(B.sel) === a[0] ? " on" : ""}" data-cmd="${esc(a[0])}" title="${esc(a[0])}">${esc(tx(a[1]))}</button>`).join("")}</div>
      ${c === "prac" ? `<p class="bd-note">${L("Solo hacen algo en tu propio servidor con <code>sv_cheats 1</code> (en partidas oficiales no funcionan, pero tampoco molestan).", "They only do something on your own server with <code>sv_cheats 1</code> (in official matches they don't work, but they don't get in the way either).")}</p>` : ""}
      ${c === "move" ? `<p class="bd-note">Juntar dos de estas en una tecla (como el «jumpthrow» o saltar y agacharse) ya no funciona en partidas oficiales: Valve lo bloquea desde agosto de 2024.</p>` : ""}`;
  }
  function renderEdit() {
    const box = $("#bdEdit"), k = B.sel;
    if (!k) { box.innerHTML = `<div class="bd-empty">${L("<b>Elige una tecla</b> del teclado o del ratón, o pulsa «Pulsa una tecla» y tócala en tu teclado.", "<b>Pick a key</b> on the keyboard or mouse, or press «Press a key» and tap it on your keyboard.")}</div>`; return; }
    const now = eff(k), was = cur(k), d = describe(now), lg = now && now !== "<unbound>" ? legality(now) : {};
    box.innerHTML = `<div class="bd-ehead"><span class="bd-key">${esc(keyName(k))}</span><div><b>${esc(d.long || L("Sin nada", "Nothing"))}</b>
        <small>${k in plan() ? L("Antes: ", "Before: ") + esc(describe(was).long || L("sin nada", "nothing")) : kindOf(k) === "mine" ? L("Lo cambiaste tú", "You changed it") : def(k) ? L("Por defecto de CS2", "CS2 default") : L("Libre", "Free")} · ${L("nombre en CS2", "name in CS2")}: <code>${esc(k)}</code></small></div>
        <button type="button" class="btn ghost sm" id="bdClose" aria-label="Cerrar">×</button></div>
      ${lg.bad ? `<div class="bd-warn bad">${esc(lg.why)}</div>` : lg.prac ? `<div class="bd-warn">${esc(lg.why)}</div>` : ""}
      <div class="seg bd-cats" id="bdCats">${CATS.map(([v, t]) => `<button type="button" data-v="${v}"${v === B.cat ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
      <div class="bd-body">${editorBody()}</div>
      <div class="bd-foot">
        ${now && now !== "<unbound>" ? `<button type="button" class="btn ghost sm" id="bdUnbind">Dejar la tecla sin nada</button>` : ""}
        ${k in plan() ? `<button type="button" class="btn ghost sm" id="bdUndo">Volver a como estaba</button>` : ""}</div>`;
  }

  function lineFor(k, cmd) { return cmd === "<unbound>" || cmd === "" ? `unbind "${k}"` : `bind "${k}" "${cmd.replace(/"/g, "")}"`; }
  function renderOut() {
    const p = plan(), keys = Object.keys(p);
    const box = $("#bdOut");
    if (!keys.length) { box.innerHTML = `<h3>Tus cambios</h3><div class="bd-empty">Aún no has cambiado ninguna tecla. Lo que cambies aparece aquí, listo para pegar en CS2.</div>`; return; }
    const lines = keys.map(k => lineFor(k, p[k]));
    // Una sola línea para la consola (en trozos si es muy larga)
    const chunks = []; let cur2 = "";
    for (const l of lines) { if (cur2 && (cur2 + "; " + l).length > 420) { chunks.push(cur2); cur2 = l; } else cur2 = cur2 ? cur2 + "; " + l : l; }
    if (cur2) chunks.push(cur2);
    const bad = keys.filter(k => legality(p[k]).bad);
    box.innerHTML = `<h3>Tus cambios <small class="tag">${keys.length}</small></h3>
      <ul class="bd-list">${keys.map(k => { const lg = legality(p[k]); return `<li class="${lg.bad ? "bad" : ""}"><button type="button" class="bd-key sm" data-k="${esc(k)}">${esc(keyName(k))}</button>
        <span>${esc(describe(p[k]).long)}</span><button type="button" class="link" data-rm="${esc(k)}" aria-label="Quitar">Quitar</button></li>`; }).join("")}</ul>
      ${bad.length ? `<div class="bd-warn bad">${bad.length === 1 ? L("Un bind no funcionará en partidas oficiales (marcado en rojo).", "One bind won't work in official matches (marked in red).") : L(`${bad.length} binds no funcionarán en partidas oficiales (marcados en rojo).`, `${bad.length} binds won't work in official matches (marked in red).`)}</div>` : ""}
      <ol class="bd-steps"><li>${L("En CS2, abre la consola", "In CS2, open the console")} (<b>${esc(keyName(Object.keys(B.st.current || {}).find(k => cur(k) === "toggleconsole") || Object.keys(B.st.defaults || {}).find(k => def(k) === "toggleconsole") || "`"))}</b>). ${L("Si no se abre, actívala en Ajustes → Juego → «Habilitar la consola de desarrollador».", "If it doesn't open, turn it on in Settings → Game → «Enable Developer Console».")}</li>
        <li>${chunks.length > 1 ? L("Pega cada línea y pulsa Intro.", "Paste each line and press Enter.") : L("Pega esta línea y pulsa Intro.", "Paste this line and press Enter.")} ${L("CS2 guarda los binds solo: no hace falta repetirlo.", "CS2 saves the binds by itself: no need to do it again.")}</li></ol>
      ${chunks.map((c, i) => `<div class="bd-code"><code>${esc(c)}</code><button type="button" class="btn sm primary" data-copyline="${i}">${chunks.length > 1 ? L(`Copiar ${i + 1} de ${chunks.length}`, `Copy ${i + 1} of ${chunks.length}`) : L("Copiar", "Copy")}</button></div>`).join("")}
      <details class="bd-more"><summary>${L("Como archivo (autoexec.cfg)", "As a file (autoexec.cfg)")}</summary>
        <p class="bd-note">${L("Si prefieres un archivo: guárdalo como <code>autoexec.cfg</code> en <code>…\\Counter-Strike Global Offensive\\game\\csgo\\cfg</code> y pon <code>+exec autoexec</code> en las opciones de lanzamiento de CS2 en Steam.",
          "If you prefer a file: save it as <code>autoexec.cfg</code> in <code>…\\Counter-Strike Global Offensive\\game\\csgo\\cfg</code> and add <code>+exec autoexec</code> to CS2's launch options in Steam.")}</p>
        <div class="bd-code"><code class="multi">${esc(lines.join("\n"))}</code><button type="button" class="btn sm" id="bdCopyCfg">Copiar</button></div></details>
      <div class="bd-foot"><button type="button" class="btn ghost sm" id="bdClear">Vaciar los cambios</button></div>`;
    box.querySelectorAll("[data-copyline]").forEach(b => b.onclick = () => copy(chunks[+b.dataset.copyline], "Copiado: pégalo en la consola de CS2"));
    $("#bdCopyCfg").onclick = () => copy("// CS2 STATS · binds\n" + lines.join("\n") + "\n", "Copiado");
  }
  function renderPacks() {
    $("#bdPacks").innerHTML = PACKS.map(pk => {
      const ks = Object.keys(pk.binds), on = ks.every(k => plan()[k] === pk.binds[k]);
      const repl = ks.filter(k => cur(k) && cur(k) !== pk.binds[k] && cur(k) !== "<unbound>").map(k => `${keyName(k)}: ${describe(cur(k)).long}`);
      return `<div class="bd-pack${on ? " on" : ""}"><b>${esc(tx(pk.name))}</b><p>${esc(tx(pk.desc))}</p>
        <div class="bd-pk">${ks.map(k => `<span><kbd>${esc(keyName(k))}</kbd> ${esc(describe(pk.binds[k]).short)}</span>`).join("")}</div>
        ${repl.length ? `<small class="muted">${L("Sustituye", "Replaces")}: ${esc(repl.join(" · "))}</small>` : ""}
        <button type="button" class="btn sm${on ? " ghost" : ""}" data-pack="${pk.id}">${on ? "Quitar el pack" : "Añadir"}</button></div>`;
    }).join("");
  }
  function rerender() { renderBoard(); renderEdit(); renderOut(); renderPacks(); }

  function setBind(k, cmd) {
    const p = { ...plan() };
    if (cmd == null || cmd === cur(k) || (cmd === "<unbound>" && !cur(k))) delete p[k]; else p[k] = cmd;
    B.st.plan.binds = p;
    clearTimeout(B.saveT);
    B.saveT = setTimeout(() => fetch("/api/binds", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ binds: p }) }).catch(() => { }), 300);
    rerender();
  }
  function select(k) {
    B.sel = k;
    const e = eff(k) || "";
    const parts = splitCmds(e);
    B.buy = parts.length && parts.every(p => /^buy\s+\w+$/.test(p)) ? parts.map(p => p.split(/\s+/)[1]) : [];
    const a = ACT_ALL.find(x => x[0] === e);
    B.cat = B.buy.length ? "buy" : a ? Object.keys(ACT).find(c => ACT[c].includes(a)) : e && e !== "<unbound>" ? "free" : B.cat;
    B.free = B.cat === "free" && !/^say(_team)?\s/.test(e) ? e : "";
    B.say = (/^say(_team)?\s+(.+)$/.exec(e) || [])[2] || "";
    renderBoard(); renderEdit();
    if (matchMedia("(max-width: 900px)").matches) $("#bdEdit").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function bindKeysUI() {
    const root = $("#bdKeys");
    root.addEventListener("click", e => {
      const kb = e.target.closest(".key[data-k], .bd-key[data-k]");
      if (kb) { select(kb.dataset.k); return; }
      const cat = e.target.closest("#bdCats button");
      if (cat) { B.cat = cat.dataset.v; renderEdit(); return; }
      const a = e.target.closest("[data-cmd]");
      if (a && B.sel) { setBind(B.sel, a.dataset.cmd); return; }
      const sy = e.target.closest("[data-say]");
      if (sy && B.sel) { const t = ($("#bdSay").value || "").replace(/["; ]+$/g, "").replace(/[";]/g, "").trim(); if (t) { B.say = t; setBind(B.sel, sy.dataset.say + " " + t); } return; }
      if (e.target.id === "bdFreeSet" && B.sel) { const t = ($("#bdFree").value || "").replace(/"/g, "").trim(); B.free = t; if (t) setBind(B.sel, t); return; }
      if (e.target.id === "bdUnbind" && B.sel) { setBind(B.sel, "<unbound>"); return; }
      if (e.target.id === "bdUndo" && B.sel) { setBind(B.sel, null); return; }
      if (e.target.id === "bdClose") { B.sel = null; renderBoard(); renderEdit(); return; }
      if (e.target.id === "bdBuyClear" && B.sel) { B.buy = []; setBind(B.sel, null); return; }
      if (e.target.id === "bdClear") { if (confirm("¿Vaciar todos los cambios de teclas?")) { B.st.plan.binds = {}; setBind("__", null); } return; }
      const rm = e.target.closest("[data-rm]");
      if (rm) { setBind(rm.dataset.rm, null); return; }
      const pk = e.target.closest("[data-pack]");
      if (pk) {
        const P = PACKS.find(x => x.id === pk.dataset.pack), p = { ...plan() };
        const on = Object.keys(P.binds).every(k => p[k] === P.binds[k]);
        Object.entries(P.binds).forEach(([k, v]) => { if (on) delete p[k]; else if (v !== cur(k)) p[k] = v; });
        B.st.plan.binds = p; setBind("__", null);
        toast(on ? "Pack quitado" : "Pack añadido a tus cambios");
      }
    });
    root.addEventListener("change", e => {
      const cb = e.target.closest("[data-buy]");
      if (!cb || !B.sel) return;
      const v = cb.dataset.buy;
      B.buy = cb.checked ? [...B.buy.filter(x => x !== v), v] : B.buy.filter(x => x !== v);
      setBind(B.sel, B.buy.length ? B.buy.map(x => "buy " + x).join("; ") : null);
    });
    $("#bdSearch").addEventListener("input", e => { B.q = e.target.value.trim().toLowerCase(); renderBoard(); });
    // «Pulsa una tecla»: la siguiente tecla o botón del ratón elige esa tecla
    $("#bdCapture").onclick = () => {
      B.capture = !B.capture;
      $("#bdCapture").classList.toggle("on", B.capture);
      $("#bdCapture").textContent = B.capture ? L("Pulsa ahora… (Esc: cancelar)", "Press it now… (Esc: cancel)") : L("Pulsa una tecla", "Press a key");
    };
    const stop = k => { B.capture = false; $("#bdCapture").classList.remove("on"); $("#bdCapture").textContent = L("Pulsa una tecla", "Press a key"); if (k) select(k); };
    document.addEventListener("keydown", e => {
      if (!B.capture) return;
      e.preventDefault(); e.stopPropagation();
      if (e.code === "Escape" && B.capture) { stop(null); return; }
      let k = CODE[e.code] || (/^Key([A-Z])$/.exec(e.code) || [])[1]?.toLowerCase() || (/^Digit(\d)$/.exec(e.code) || [])[1]
        || (/^Numpad(\d)$/.exec(e.code) ? "KP_" + e.code.slice(6) : null) || (/^F(\d{1,2})$/.test(e.code) ? e.code : null);
      if (!k) { toast("Esa tecla no se puede usar en CS2"); return; }
      stop(k);
    }, true);
    document.addEventListener("mousedown", e => {
      if (!B.capture || e.target.closest("#bdCapture")) return;
      e.preventDefault();
      stop(["MOUSE1", "MOUSE3", "MOUSE2", "MOUSE4", "MOUSE5"][e.button]);
    }, true);
    document.addEventListener("wheel", e => { if (B.capture) { e.preventDefault(); stop(e.deltaY < 0 ? "MWHEELUP" : "MWHEELDOWN"); } }, { passive: false, capture: true });
  }

  // ================================================================== MIRAS
  // Códigos de mira de CS2 («CS» + 44 letras, desde la actualización de septiembre de 2026) y los antiguos
  // («CSGO-xxxxx-…», del CS:GO). Mismo alfabeto que los códigos de partida; el último carácter es el más significativo.
  const DICT = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789";
  function bytesOf(code) {
    const legacy = /^CSGO(-?[A-Za-z0-9]{5}){5}$/.test(code);
    const body = legacy ? code.slice(4).replace(/-/g, "") : /^CS[A-Za-z0-9]{44}$/.test(code) ? code.slice(2) : null;
    if (!body) return null;
    let n = 0n;
    for (const ch of [...body].reverse()) { const i = DICT.indexOf(ch); if (i < 0) return null; n = n * 57n + BigInt(i); }
    const len = legacy ? 18 : 32, out = new Array(len);
    for (let i = len - 1; i >= 0; i--) { out[i] = Number(n & 255n); n >>= 8n; }
    if (n) return null;
    const sum = out.slice(1).reduce((a, b) => a + b, 0) & 255;
    return out[0] === sum ? { legacy, b: out } : null;
  }
  const i8 = v => v > 127 ? v - 256 : v;
  const LEG_COLORS = [[250, 50, 50], [50, 250, 50], [250, 250, 50], [50, 50, 250], [50, 250, 250]];
  // → { px: true si viene en píxeles, gap, len, thick, dot, t, rgba, outline: {w, rgba}, style, recoil, screen }
  function decodeXhair(code, screen = 1080) {
    const d = bytesOf(String(code || "").trim()); if (!d) return null;
    const b = d.b;
    if (!d.legacy) {
      if (b[1] !== 1) return null;
      const bits = (b[18] | b[19] << 8 | b[20] << 16 | b[21] << 24) >>> 0;
      let gap = b[14] | b[15] << 8; if (gap > 32767) gap -= 65536;
      return { px: true, screen: (b[2] | b[3] << 8) || 1080, style: b[4] & 31, recoil: !!(b[4] & 32), dot: !!(b[4] & 64), t: !!(b[4] & 128),
        rgba: [b[5], b[6], b[7], b[8]], outline: { w: b[13] >> 6, rgba: [b[9], b[10], b[11], b[12]] }, thick: b[13] & 63,
        gap, len: b[16], spread: b[17], split: { dist: bits & 127, inner: Math.min((bits >> 7) & 127, 100) / 100,
          outer: (Math.min((bits >> 14) & 127, 70) + 30) / 100, ratio: Math.min((bits >> 21) & 127, 100) / 100 } };
    }
    // Antiguo (CS:GO): tamaños en «unidades» de una pantalla de 480 de alto
    if (b[1] !== 1 && b[1] !== 3 && b[1] !== 4) return null;
    if (b[1] === 1) {
      const H = screen / 480, size = b[14] / 10, th = b[12] / 10, gap = i8(b[2]) / 10, ci = b[10] & 7;
      const rgb = ci < 5 ? LEG_COLORS[ci] : [b[4], b[5], b[6]];
      return { px: false, legacy: true, screen, style: (b[13] & 15) >> 1, dot: !!(b[13] & 16), t: !!(b[13] & 128), recoil: !!(b[8] & 128),
        rgba: [...rgb, b[13] & 64 ? b[7] : 255], outline: { w: b[10] & 8 ? Math.max(1, Math.round(b[3] / 2)) : 0, rgba: [0, 0, 0, 255] },
        len: Math.max(1, Math.round(size * H)), thick: Math.max(1, Math.round(th * H)), inner: Math.max(0, Math.ceil((4 + gap) * screen / 1200)),
        raw: { size, th, gap } };
    }
    const bits = (b[10] | b[11] << 8 | b[12] << 16 | b[13] << 24) >>> 0;
    return { px: true, legacy: true, screen: (b[14] | b[15] << 8) || 1080, style: b[2] & 15, recoil: !!(b[2] & 16), dot: !!(b[2] & 64),
      t: !!(b[2] & 128), rgba: [b[3], b[4], b[5], b[6]], outline: { w: b[1] === 3 ? (b[2] & 32 ? 1 : 0) : (b[13] >> 4) & 3, rgba: [0, 0, 0, 255] },
      gap: b[7], len: b[8], thick: (bits >> 23) & 31 };
  }
  const BGS = { dark: ["#2a2d33", "#1d1f24"], light: ["#d9d2c3", "#bfb6a5"], sky: ["#8fb9e3", "#c9dff2"], sand: ["#c9a46a", "#a7834f"] };
  function drawXhair(cv, x, o = {}) {
    const zoom = o.zoom || 2, bg = BGS[o.bg || "dark"] || BGS.dark;
    const W = cv.clientWidth || 120, H = cv.clientHeight || 120, dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    const g = cv.getContext("2d");
    const gr = g.createLinearGradient(0, 0, 0, cv.height); gr.addColorStop(0, bg[0]); gr.addColorStop(1, bg[1]);
    g.fillStyle = gr; g.fillRect(0, 0, cv.width, cv.height);
    if (!x) return;
    const s = zoom * dpr;                       // un píxel de la mira = s píxeles del lienzo
    // Todas se dibujan como se verían en una pantalla de 1080 de alto, para poder compararlas entre sí
    const k = x.px ? 1080 / (x.screen || 1080) : 1;
    const T = Math.max(1, Math.round((x.thick || 1) * k)), L = Math.round((x.len || 0) * k);
    const inner = x.inner != null ? x.inner : T / 2 + Math.round((x.gap || 0) * k);
    const cx = Math.round(cv.width / 2 / s) + (T % 2 ? .5 : 0), cy = Math.round(cv.height / 2 / s) + (T % 2 ? .5 : 0);
    const rects = [];
    if (L > 0) {
      rects.push([cx + inner, cy - T / 2, L, T], [cx - inner - L, cy - T / 2, L, T], [cx - T / 2, cy + inner, T, L]);
      if (!x.t) rects.push([cx - T / 2, cy - inner - L, T, L]);
    }
    if (x.dot) rects.push([cx - T / 2, cy - T / 2, T, T]);
    const col = a => `rgba(${a[0]},${a[1]},${a[2]},${(a[3] ?? 255) / 255})`;
    const ow = x.outline?.w || 0;
    if (ow) { g.fillStyle = col(x.outline.rgba); rects.forEach(([a, b, w, h]) => g.fillRect(Math.round((a - ow) * s), Math.round((b - ow) * s), Math.round((w + 2 * ow) * s), Math.round((h + 2 * ow) * s))); }
    g.fillStyle = col(x.rgba);
    rects.forEach(([a, b, w, h]) => g.fillRect(Math.round(a * s), Math.round(b * s), Math.round(w * s), Math.round(h * s)));
  }
  const STYLE_N = ["Por defecto", "Por defecto estática", "Clásica", "Clásica dinámica", "Clásica estática", "Antigua"];
  const STYLE_EN = ["default", "default static", "classic", "classic dynamic", "classic static", "legacy"];
  function xhairFacts(x) {
    if (!x) return "";
    const f = [];
    if (x.px) f.push(L(`Largo ${x.len}`, `Length ${x.len}`), L(`grosor ${x.thick}`, `thickness ${x.thick}`), L(`hueco ${x.gap}`, `gap ${x.gap}`));
    else f.push(L(`Tamaño ${x.raw.size}`, `Size ${x.raw.size}`), L(`grosor ${x.raw.th}`, `thickness ${x.raw.th}`), L(`hueco ${x.raw.gap}`, `gap ${x.raw.gap}`));
    if (x.dot) f.push(L("con punto", "with dot"));
    if (x.t) f.push(L("en T", "T style"));
    if (x.outline?.w) f.push(L("con borde", "outlined"));
    if (x.recoil) f.push(L("sigue el retroceso", "follows recoil"));
    if (STYLE_N[x.style]) f.push(EN() ? STYLE_EN[x.style] : STYLE_N[x.style].toLowerCase());
    return f.join(" · ") + (x.px ? L(` · en píxeles de una pantalla de ${x.screen} de alto`, ` · in pixels on a ${x.screen}-tall screen`) : L(" · código del CS:GO", " · CS:GO code"));
  }

  const M = { d: null, bg: localStorage.getItem("cs2fp.xhBg") || "dark", zoom: +localStorage.getItem("cs2fp.xhZoom") || 2, q: "", tab: "people", tryCode: "" };
  function xhCard(code, title, sub, extra = "") {
    const x = decodeXhair(code);
    return `<div class="xh-card"><canvas class="xh-cv" data-code="${esc(code)}" aria-label="Vista previa de la mira"></canvas>
      <div class="xh-meta"><b title="${esc(title)}" translate="no">${esc(title)}</b>${sub ? `<small>${sub}</small>` : ""}${extra}
        ${x ? "" : `<small class="muted">Código que la app no sabe dibujar</small>`}</div>
      <button type="button" class="btn sm" data-xcopy="${esc(code)}">Copiar</button></div>`;
  }
  function paintAll(root) { root.querySelectorAll("canvas.xh-cv, canvas.xh-big").forEach(cv => drawXhair(cv, decodeXhair(cv.dataset.code), { bg: M.bg, zoom: cv.classList.contains("xh-big") ? M.zoom * 1.5 : M.zoom })); }

  async function loadMiras() {
    try { M.d = await api("/api/miras"); } catch { $("#bdMiras").innerHTML = `<div class="empty">No se pudieron leer las miras.</div>`; return; }
    renderMiras();
  }
  function renderMiras() {
    const box = $("#bdMiras"), d = M.d;
    if (!d) return;
    const st = d.status || {};
    const mine = d.mine || [], top = mine[0];
    const people = (d.people || []).filter(p => !M.q || (p.name || "").toLowerCase().includes(M.q));
    const tabs = [["people", `${L("Compañeros y rivales", "Teammates and opponents")} · ${(d.people || []).length}`], ["popular", "Las más repetidas"], ["pros", `${L("Profesionales", "Pros")} · ${(d.pros || []).length}`]];
    const nPart = n => EN() ? `${n} ${n === 1 ? "match" : "matches"}` : `${n} ${n === 1 ? "partida" : "partidas"}`;
    const dec = v => EN() ? String(v) : String(v).replace(".", ",");
    box.innerHTML = `
      ${st.running ? `<div class="xh-prog">${L(`Leyendo las miras de tus demos… ${st.done || 0} de ${st.total || "?"}`, `Reading the crosshairs in your demos… ${st.done || 0} of ${st.total || "?"}`)}</div>` : ""}
      <div class="xh-top">
        <div class="xh-hero">${top ? `<canvas class="xh-big" data-code="${esc(top.code)}"></canvas>
          <div><h3>Tu mira</h3><p class="xh-code"><code>${esc(top.code)}</code></p>
            <p class="muted">${esc(xhairFacts(decodeXhair(top.code)))}</p>
            <p class="muted">${L(`En ${nPart(top.n)} desde el ${esc(sdate(top.first))}`, `In ${nPart(top.n)} since ${esc(sdate(top.first))}`)}</p>
            <button type="button" class="btn sm primary" data-xcopy="${esc(top.code)}">Copiar el código</button></div>`
          : `<div class="bd-empty">${st.running ? "Buscando tu mira en las demos…" : "Aún no hay ninguna demo tuya con la mira. Sale de las demos de tus partidas (las que la app descarga o importas)."}</div>`}</div>
        <div class="xh-try"><h3>Probar un código</h3>
          <div class="bd-row"><input id="xhTry" placeholder="CS… o CSGO-…" value="${esc(M.tryCode)}" spellcheck="false" aria-label="Código de mira"></div>
          <canvas class="xh-big" id="xhTryCv" data-code="${esc(M.tryCode)}"></canvas><p class="muted" id="xhTryInfo">${esc(M.tryCode ? xhairFacts(decodeXhair(M.tryCode)) || "Ese código no es válido" : "Pega el código de cualquier mira para verla.")}</p>
          <div class="xh-ctrls"><div class="seg" id="xhBg">${[["dark", "Oscuro"], ["light", "Claro"], ["sky", "Cielo"], ["sand", "Arena"]].map(([v, t]) => `<button type="button" data-v="${v}"${v === M.bg ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
            <div class="seg" id="xhZoom">${[1, 2, 3].map(z => `<button type="button" data-v="${z}"${z === M.zoom ? ' class="on"' : ""}>${z}×</button>`).join("")}</div></div>
          <p class="bd-note">En CS2: Ajustes → Juego → Mira → «Compartir o importar» y pega el código.</p></div>
      </div>
      ${mine.length > 1 ? `<h3 class="xh-h">Tus miras y cómo te fue con cada una</h3>
        <div class="xh-list">${mine.map(m => xhCard(m.code, sdate(m.first) + (m.last && m.last.slice(0, 10) !== m.first.slice(0, 10) ? " → " + sdate(m.last) : ""),
          `${nPart(m.n)}${m.rating != null ? ` · rating ${dec(m.rating)}` : ""}${m.hs_pct != null ? ` · HS ${dec(m.hs_pct)}%` : ""}${m.win != null ? ` · ${dec(m.win)}% ${L("victorias", "wins")}` : ""}`)).join("")}</div>
        <p class="bd-note">Con pocas partidas, la diferencia entre miras puede ser casualidad.</p>` : ""}
      <div class="seg xh-tabs" id="xhTabs">${tabs.map(([v, t]) => `<button type="button" data-v="${v}"${v === M.tab ? ' class="on"' : ""}>${t}</button>`).join("")}</div>
      <div id="xhTab">${M.tab === "people" ? `<input id="xhQ" class="bd-search" type="search" placeholder="Buscar jugador" value="${esc(M.q)}">
          <div class="xh-list">${people.slice(0, 60).map(p => xhCard(p.code, p.name || p.steamid, `${nPart(p.n)} ${L("contigo", "with you")} · ${p.mates ? (p.mates === p.n ? L("compañero", "teammate") : L(`${p.mates} de compañero`, `${p.mates} as teammate`)) : L("rival", "opponent")}`)).join("") || `<div class="bd-empty">Nadie con ese nombre.</div>`}</div>`
        : M.tab === "popular" ? `<div class="xh-list">${(d.popular || []).map(p => xhCard(p.code, L(`${p.players} jugadores`, `${p.players} players`), L("la usan igual", "use the same one"))).join("") || `<div class="bd-empty">Ninguna mira se repite todavía.</div>`}</div>`
        : `<div class="xh-list">${(d.pros || []).map(p => xhCard(p.code, p.name, [p.team, p.map ? p.map.replace(/^de_/, "") : ""].filter(Boolean).join(" · "))).join("")
            || `<div class="bd-empty">Deja demos de profesionales en la carpeta <b>demos\\pro</b> (apartado Lineups → Demos de profesionales) y aquí saldrá la mira de cada uno.</div>`}</div>`}</div>`;
    paintAll(box);
    if (st.running) { clearTimeout(M.t); M.t = setTimeout(() => { if (curViewIs("binds")) loadMiras(); }, 4000); }
  }
  const curViewIs = v => document.body.dataset.view === v;

  function bindMirasUI() {
    const box = $("#bdMiras");
    box.addEventListener("click", e => {
      const c = e.target.closest("[data-xcopy]");
      if (c) { copy(c.dataset.xcopy, "Código copiado: en CS2, Mira → Compartir o importar"); return; }
      const bg = e.target.closest("#xhBg button");
      if (bg) { M.bg = bg.dataset.v; localStorage.setItem("cs2fp.xhBg", M.bg); box.querySelectorAll("#xhBg button").forEach(x => x.classList.toggle("on", x === bg)); paintAll(box); return; }
      const z = e.target.closest("#xhZoom button");
      if (z) { M.zoom = +z.dataset.v; localStorage.setItem("cs2fp.xhZoom", M.zoom); box.querySelectorAll("#xhZoom button").forEach(x => x.classList.toggle("on", x === z)); paintAll(box); return; }
      const t = e.target.closest("#xhTabs button");
      if (t) { M.tab = t.dataset.v; renderMiras(); }
    });
    box.addEventListener("input", e => {
      if (e.target.id === "xhTry") {
        M.tryCode = e.target.value.trim();
        const cv = $("#xhTryCv"); cv.dataset.code = M.tryCode;
        drawXhair(cv, decodeXhair(M.tryCode), { bg: M.bg, zoom: M.zoom * 1.5 });
        $("#xhTryInfo").textContent = M.tryCode ? xhairFacts(decodeXhair(M.tryCode)) || "Ese código no es válido" : "Pega el código de cualquier mira para verla.";
      } else if (e.target.id === "xhQ") {
        M.q = e.target.value.trim().toLowerCase();
        clearTimeout(M.qt); M.qt = setTimeout(() => { renderMiras(); const q = $("#xhQ"); if (q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); } }, 200);
      }
    });
  }
  // ================================================================== pestaña
  let inited = false;
  window.Binds = {
    visible(v) {
      if (!v) return;
      if (!inited) { inited = true; bindMirasUI(); }
      loadKeys(); loadMiras();
    },
    decode: decodeXhair, draw: drawXhair,
  };
  if (location.hash === "#binds") setTimeout(() => window.Binds.visible(true), 0);
})();
