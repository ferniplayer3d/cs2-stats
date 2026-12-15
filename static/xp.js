// Nivel y prestigio: barra en el menú lateral (encima de Buscar) y ventana con el detalle de la XP.
// El cálculo está en cs2stats/xp.py; la barra se refresca con /api/status (pollStatus en app.js).
(() => {
  const SEEN = "cs2fp.xpSeen";
  const n = v => Number(v || 0).toLocaleString("es-ES", { useGrouping: "always" });   // también 1.000 (no «1000»)
  // Color del nivel por tramos, como las insignias de perfil
  const band = l => l >= 50 ? "b6" : l >= 40 ? "b5" : l >= 30 ? "b4" : l >= 20 ? "b3" : l >= 10 ? "b2" : "b1";
  const badge = (x, big) => `<span class="lvl-badge ${band(x.level)}${big ? " big" : ""}" aria-hidden="true"><b>${x.level}</b>${x.prestige ? `<i class="lvl-pres" title="Prestigio ${x.prestige}">★${x.prestige}</i>` : ""}</span>`;
  let last = null, acc = null;

  function render(x, a) {
    const el = $("#sideLvl"); if (!el || !x) return;
    const pct = Math.min(100, 100 * x.xp / x.need);
    const key = `${x.prestige}|${x.level}|${x.xp}`;
    el.hidden = false;
    if (el.dataset.k !== key) {
      el.dataset.k = key;
      el.innerHTML = `${badge(x)}
        <span class="lvl-info">
          <span class="lvl-top"><b>Nivel ${x.level}</b>${x.prestige ? `<small>Prestigio ${x.prestige}</small>` : ""}</span>
          <span class="lvl-bar"><i style="width:${pct.toFixed(1)}%"></i></span>
          <small class="lvl-xp">${n(x.xp)} / ${n(x.need)} XP</small>
        </span>`;
      el.style.setProperty("--p", pct.toFixed(1));
      el.setAttribute("aria-label", `Nivel ${x.level}${x.prestige ? `, prestigio ${x.prestige}` : ""}: ${n(x.xp)} de ${n(x.need)} XP`);
    }
    // ¿Has subido desde la última vez? (por cuenta; la primera vez solo se apunta)
    if (a === undefined) return;   // sin cuenta (primera carga): solo se pinta
    a = a || "";
    let seen = {}; try { seen = JSON.parse(localStorage.getItem(SEEN) || "{}"); } catch { }
    const now = x.prestige * 100 + x.level, before = seen[a];
    if (before != null && now > before && acc === a) {
      const up = Math.floor(now / 100) > Math.floor(before / 100);
      toast(up ? `¡Prestigio ${x.prestige}! Vuelves al nivel ${x.level}` : `¡Subes al nivel ${x.level}!`, 5000);
      el.classList.remove("lvl-up"); void el.offsetWidth; el.classList.add("lvl-up");
    }
    if (before !== now) { seen[a] = now; try { localStorage.setItem(SEEN, JSON.stringify(seen)); } catch { } }
    acc = a; last = x;
  }

  async function openDlg() {
    let d = $("#xpDlg");
    if (!d) {
      d = document.createElement("dialog"); d.id = "xpDlg"; d.className = "xp-dlg";
      document.body.appendChild(d);
      d.addEventListener("click", e => { if (e.target === d) d.close(); });
    }
    d.innerHTML = `<div class="empty loading">Cargando…</div>`;
    if (!d.open) d.showModal();
    const x = await api("/api/xp");
    const pct = Math.min(100, 100 * x.xp / x.need);
    const left = x.need - x.xp, games = x.avg ? Math.max(1, Math.ceil(left / x.avg)) : null;
    const lbl = { ...Object.fromEntries(x.rates.map(r => [r.key, r.label])), retos: "Retos semanales" };
    const res = { W: ["Victoria", "up"], L: ["Derrota", "down"], T: ["Empate", ""] };
    d.innerHTML = `
      <button class="close set-close" aria-label="Cerrar" onclick="this.closest('dialog').close()">✕</button>
      <div class="xp-head">
        ${badge(x, true)}
        <div class="xp-sum">
          <h3>Nivel ${x.level}${x.prestige ? ` · Prestigio ${x.prestige}` : ""}</h3>
          <div class="lvl-bar big"><i style="width:${pct.toFixed(1)}%"></i></div>
          <p>${games ? `Te faltan ${n(left)} XP para subir: ${games === 1 ? "más o menos 1 partida" : `unas ${games} partidas`}` : `Te faltan ${n(left)} XP para subir`}</p>
          <p class="aim-note">${n(x.total)} XP en ${n(x.matches)} partidas · ${n(x.avg)} XP de media por partida. El nivel máximo es el ${x.max_level}: al pasarlo subes de prestigio y vuelves al nivel ${x.prestige_level}.</p>
          ${x.reset_at ? `<p class="aim-note">Contando desde el reinicio del ${esc(new Date(x.reset_at).toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" }))}.</p>` : ""}
        </div>
      </div>
      <div class="xp-cols">
        <section>
          <h4>Cómo se gana XP</h4>
          <table class="xp-rates"><tbody>${x.rates.map(r => `<tr><td>${esc(r.label)}</td><td class="n">+${n(r.xp)}</td></tr>`).join("")}</tbody></table>
          <p class="aim-note">Las partidas importadas de csstats no traen MVPs, KAST ni utilidad: con demo o en vivo se gana más XP.</p>
        </section>
        <section>
          <h4>Tus últimas partidas</h4>
          <ul class="xp-recent">${x.recent.map(m => `<li>
            <span class="xp-m"><b>${esc((m.map || "").replace(/^(de|cs)_/, "").replace(/^./, c => c.toUpperCase()))}</b>
              <small class="${(res[m.result] || ["", ""])[1]}">${(res[m.result] || ["—"])[0]} ${esc(m.score)}</small></span>
            <span class="xp-g">+${n(m.xp)} XP${m.prestige_up ? ` <em class="xp-up">★ Prestigio ${m.after.prestige}</em>` : m.level_up ? ` <em class="xp-up">▲ Nivel ${m.after.level}</em>` : ""}</span>
          </li>`).join("") || `<li class="empty">Aún no hay partidas.</li>`}</ul>
          <h4>De dónde sale tu XP</h4>
          <div class="xp-src">${x.sources.slice(0, 8).map(s => `<div><span>${esc(lbl[s.key] || s.key)}</span><i style="width:${(100 * s.xp / (x.sources[0].xp || 1)).toFixed(1)}%"></i><b>${n(s.xp)}</b></div>`).join("")}</div>
        </section>
      </div>`;
  }

  window.renderXp = render;
  document.addEventListener("click", e => { if (e.target.closest("#sideLvl")) openDlg(); });
  api("/api/xp").then(x => render({ prestige: x.prestige, level: x.level, xp: x.xp, need: x.need })).catch(() => { });
})();
