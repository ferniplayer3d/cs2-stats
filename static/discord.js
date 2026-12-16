"use strict";
// =====================================================================
// Discord: envío por webhook (Configuración → Discord) de clips 2D y 3D, tarjetas (año, mes, partida) y
// resúmenes de partida. Solo se envía al pulsar «Enviar a Discord» o, si lo activas, el resumen de cada
// partida nueva. La dirección del webhook queda en la app y aquí solo se enseñan sus últimas letras.
// =====================================================================
const Discord = (() => {
  let st = { ready: false }, busy = false;
  const post = (body) => fetch("/api/discord/send", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(r => r.json().then(j => { if (!r.ok || j.error) throw new Error(j.error || r.status); return j; }));
  async function refresh() { try { st = await api("/api/discord"); } catch { } return st; }
  const tx = s => (s && window.I18N ? I18N.t(s) : s);   // lo que va a Discord, en el idioma de la app
  async function run(label, fn) {
    if (!st.ready) { toast("Primero pon tu webhook en Configuración → Discord", 5000); settingsPage = "discord"; openSettings(); return; }
    if (busy) { toast("Ya se está enviando algo a Discord"); return; }
    busy = true; toast(label + "…", 60000);
    try { const r = await fn(); toast(r && r.compressed ? "Enviado a Discord (comprimido para caber en 10 MB) ✓" : "Enviado a Discord ✓", 4000); return true; }
    catch (e) { toast("Discord: " + e.message, 7000); return false; }
    finally { busy = false; }
  }
  const sendFile = (path, text = "") => run("Enviando a Discord (si pasa de 10 MB se comprime antes)", () => post({ path, text: tx(text) }));
  const sendMatch = (id, text = "") => run("Enviando el resumen a Discord", () => post({ match: id, text: tx(text) }));
  const sendImage = (blob, text = "", name = "cs2stats.png") => run("Enviando la imagen a Discord", async () => {
    const f = new FormData(); f.append("file", blob, name); f.append("text", tx(text));
    const r = await fetch("/api/discord/send", { method: "POST", body: f }); const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || r.status); return j;
  });
  const sendCanvas = (c, text, name) => new Promise(res => c.toBlob(b => res(sendImage(b, text, name)), "image/png"));
  // Botón para poner junto a «Guardar»/«Mostrar en la carpeta»
  const button = (id, cls = "btn ghost") => st.ready ? `<button class="${cls}" id="${id}" title="Enviarlo al canal de tu webhook de Discord">${ICON_DC} Enviar a Discord</button>` : "";
  const ICON_DC = `<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" style="vertical-align:-2px"><path d="M19.6 5.3A17 17 0 0 0 15.4 4l-.5 1a15.7 15.7 0 0 0-5.8 0l-.5-1a17 17 0 0 0-4.2 1.3C1.7 9.3 1 13.2 1.3 17a17 17 0 0 0 5.2 2.6l1.1-1.8c-.6-.2-1.2-.5-1.7-.8l.4-.3a12 12 0 0 0 11.4 0l.4.3c-.5.3-1.1.6-1.7.8l1.1 1.8a17 17 0 0 0 5.2-2.6c.4-4.4-.7-8.3-3.1-11.7ZM8.7 14.7c-1 0-1.9-1-1.9-2.1s.8-2.1 1.9-2.1 1.9 1 1.9 2.1-.8 2.1-1.9 2.1Zm6.6 0c-1 0-1.9-1-1.9-2.1s.8-2.1 1.9-2.1 1.9 1 1.9 2.1-.8 2.1-1.9 2.1Z"/></svg>`;

  // ---------- Estado en Discord mientras juegas (Rich Presence: cs2stats/discord_rpc.py)
  const RPC_OPTS = [["map", "Modo y mapa"], ["score", "Marcador"], ["kda", "Tus bajas, muertes y asistencias"],
    ["premier", "Tu puntuación Premier"], ["menu", "En el menú: tu última partida"], ["profile", "Botón a tu perfil de Steam"]];
  let rpc = null;
  const L = (es, en) => window.I18N && I18N.lang === "en" ? en : es;    // frases con enlaces o datos: enteras en cada idioma
  function rpcPreview(o) {
    const l1 = ["Competitivo", o.map ? "Mirage" : ""].filter(Boolean).join(" · ");
    const l2 = [o.score ? "9–7" : "", o.kda ? "14/8/3" : "", o.premier ? "Premier 18.883" : ""].filter(Boolean).join(" · ");
    return `<div class="rpc-prev" aria-label="Así se verá en tu perfil de Discord"><small>JUGANDO A UN JUEGO</small>
      <div class="rpc-card"><div class="rpc-ico" aria-hidden="true">${ICON_DC}</div><div class="rpc-txt"><b>Tu aplicación</b>
        <span>${esc(l1)}</span>${l2 ? `<span>${esc(l2)}</span>` : ""}<span class="muted">12:31 transcurrido</span></div></div>
      ${o.profile ? `<span class="rpc-btn">Perfil de Steam</span>` : ""}</div>`;
  }
  async function renderRpc() {
    const el = $("#dcRpc"); if (!el) return;
    try { rpc = await api("/api/discord/rpc"); } catch { el.innerHTML = ""; return; }
    const o = rpc;
    const state = !o.windows ? `<span class="bad">Solo funciona en Windows</span>`
      : !o.on ? `<span class="muted">Apagado</span>`
      : !o.appid ? `<span class="muted">Falta el Application ID</span>`
      : o.error ? `<span class="bad">${esc(o.error)}</span>`
      : o.closed ? `<span class="muted">Discord no está abierto en este PC: se conectará solo cuando lo abras</span>`
      : o.connected ? `<span class="up">● ${L("Conectado a Discord", "Connected to Discord")}${o.user ? L(" como ", " as ") + `<span translate="no">${esc(o.user)}</span>` : ""}</span> · ${o.showing ? L(`enseñando «${esc(o.showing)}»`, `showing «${esc(o.showing)}»`) : L("sin partida ahora mismo", "no match right now")}`
      : `<span class="muted">Esperando a que abras CS2 (y Discord)</span>`;
    el.innerHTML = `<b>Estado en Discord mientras juegas</b>
      <p>Tus amigos ven en tu perfil de Discord el modo, el mapa, el marcador y tus bajas, en directo. La app habla solo con el Discord abierto en este PC: no hace falta bot ni contraseña.</p>
      <div class="rpc-grid"><div>
        <label class="switch"><input type="checkbox" id="rpcOn" ${o.on ? "checked" : ""}> Enseñar mi partida en Discord</label>
        <div class="dc-row"><input id="rpcApp" inputmode="numeric" autocomplete="off" spellcheck="false" value="${esc(o.appid || "")}" placeholder="Application ID (solo números)" aria-label="Application ID de Discord">
          <button class="btn primary" id="rpcSave">Guardar</button><button class="btn ghost" id="rpcTest" ${o.appid ? "" : "disabled"}>Probar</button></div>
        <p class="rpc-state">${state}</p>
        <div class="rpc-opts">${RPC_OPTS.map(([k, t]) => `<label class="switch"><input type="checkbox" data-rpc="${k}" ${o[k] ? "checked" : ""}> ${t}</label>`).join("")}</div>
      </div>${rpcPreview(o)}</div>
      <details class="rpc-how" ${o.appid ? "" : "open"}><summary>Cómo conseguir el Application ID (2 minutos, una sola vez)</summary>
        <ol><li>${L("Entra en", "Go to")} <a href="https://discord.com/developers/applications" target="_blank" rel="noopener">discord.com/developers/applications</a> ${L("con tu cuenta de Discord.", "with your Discord account.")}</li>
          <li>Pulsa «New Application» y ponle el nombre que quieres que salga detrás de «Jugando a» (por ejemplo «CS2» o «Counter-Strike 2»).</li>
          <li>En «General Information», copia el «Application ID» (solo números) y pégalo aquí.</li>
          <li>En Discord: Ajustes de usuario → Privacidad de actividad → activa «Compartir tu actividad».</li></ol>
        <p class="aim-note">No hace falta el «Public Key», ni crear un bot, ni ningún token. Si quieres una imagen, súbela en tu aplicación de Discord (Rich Presence → Art Assets); si no, sale solo el texto.</p></details>`;
    const save = async body => {
      const r = await fetch("/api/discord/rpc", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(r => r.json());
      if (r.ok === false) { toast(r.message, 6000); return null; }
      return r;
    };
    $("#rpcOn").onchange = async e => {
      const on = e.target.checked, appid = $("#rpcApp").value.trim();
      if (on && !appid) { toast("Pega primero el Application ID (abajo te explico cómo)", 5000); $("#rpcApp").focus(); }
      const r = await save({ on, appid });
      if (r) toast(on ? "Tu partida saldrá en Discord" : "Estado en Discord apagado");
      setTimeout(renderRpc, 1500);
    };
    $("#rpcSave").onclick = async () => {
      const appid = $("#rpcApp").value.replace(/\s+/g, "");
      if (!appid) { $("#rpcApp").focus(); return; }
      const r = await save({ appid, on: true });
      if (r) toast("Guardado ✓");
      setTimeout(renderRpc, 1500);
    };
    $("#rpcApp").onkeydown = e => { if (e.key === "Enter") $("#rpcSave").click(); };
    $("#rpcTest").onclick = async () => {
      toast("Hablando con Discord…", 8000);
      const r = await save({ test: true });
      if (r) toast(r.message, 7000);
      renderRpc();
    };
    el.querySelectorAll("[data-rpc]").forEach(c => c.onchange = async () => {
      const r = await save({ [c.dataset.rpc]: c.checked });
      if (r) { rpc = r; el.querySelector(".rpc-prev").outerHTML = rpcPreview(r); }
    });
  }

  // ---------- Configuración → Discord
  async function renderPage() {
    const el = $("#discordPage"); if (!el) return;
    await refresh();
    el.innerHTML = `
      <div class="item" id="dcRpc"><div class="item muted loading">Cargando…</div></div>
      <div class="item"><b>Webhook del canal</b>
        ${st.ready ? `<p>Conectado <code>${esc(st.hint)}</code> <span class="up">✓</span></p>` : `<p class="muted">Sin conectar.</p>`}
        <div class="dc-row"><input type="password" id="dcUrl" placeholder="https://discord.com/api/webhooks/…" autocomplete="off" spellcheck="false" aria-label="Dirección del webhook">
          <button class="btn primary" id="dcSave">${st.ready ? "Cambiar" : "Conectar"}</button>${st.ready ? `<button class="btn ghost" id="dcTest">Enviar prueba</button><button class="btn ghost" id="dcDel">Desconectar</button>` : ""}</div>
        <p class="aim-note">En Discord: ajustes del canal → Integraciones → Webhooks → Nuevo webhook → «Copiar URL del webhook», y pégala aquí.
          Es como una contraseña del canal: se guarda solo en esta app y nunca sale en las exportaciones.</p></div>
      <div class="item"><b>Qué se envía</b>
        <p>Nada se envía solo salvo lo que actives aquí. Con el webhook puesto aparece «Enviar a Discord» en los clips 2D y 3D, el resumen del año, tu mes, las tarjetas de partida y el detalle de cada partida.</p>
        <label class="switch"><input type="checkbox" id="dcAuto" ${st.auto ? "checked" : ""} ${st.ready ? "" : "disabled"}> Publicar el resumen de cada partida nueva al terminar (mapa, resultado, K/D, ADR, rating, Premier y tu mejor jugada)</label>
        <p class="aim-note">Solo partidas de las últimas 6 horas, una vez cada una (al importar demos antiguas no se publica nada). Los vídeos de más de ${st.max_mb || 10} MB se comprimen a 720p${st.ffmpeg ? "" : " (hace falta ffmpeg: Configuración → Clips)"}.</p></div>`;
    const save = async webhook => {
      const r = await fetch("/api/discord", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ webhook }) }).then(r => r.json());
      if (r.error) { toast(r.error, 6000); return; }
      st = r; toast(webhook ? "Webhook de Discord guardado ✓" : "Discord desconectado"); renderPage();
    };
    $("#dcSave").onclick = () => { const v = $("#dcUrl").value.trim(); if (!v) { $("#dcUrl").focus(); return; } save(v); };
    $("#dcUrl").onkeydown = e => { if (e.key === "Enter") $("#dcSave").click(); };
    const t = $("#dcTest"); if (t) t.onclick = () => run("Enviando un mensaje de prueba", () => post({ test: true }));
    const d = $("#dcDel"); if (d) d.onclick = () => { if (confirm("¿Quitar el webhook de Discord de la app?")) save(""); };
    renderRpc();
    $("#dcAuto").onchange = async e => {
      st = await fetch("/api/discord", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ auto: e.target.checked }) }).then(r => r.json());
      toast(st.auto ? "Se publicará el resumen de cada partida nueva" : "Resumen automático desactivado");
    };
  }
  refresh();
  return { refresh, renderPage, sendFile, sendMatch, sendImage, sendCanvas, button, get ready() { return st.ready; } };
})();
window.Discord = Discord;
