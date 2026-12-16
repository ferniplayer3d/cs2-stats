"""CS2 Stats — tus estadísticas de CS2 en local. Ejecuta: python app.py"""
import threading
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, make_response, redirect, request, send_from_directory
from werkzeug.utils import secure_filename

import json
import os
import time
from datetime import datetime

from cs2stats import config, csstats_import, db, faceit, gsi, importer, logros, remote, xp

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 ** 3  # demos grandes


# ---------- GSI ----------
@app.post("/gsi")
def gsi_endpoint():
    data = request.get_json(silent=True) or {}
    if (data.get("auth") or {}).get("token") != config.gsi_token():
        abort(403)
    gsi.handle(data)
    return "", 200


# ---------- Ver la app desde el móvil (cs2stats/remote.py) ----------
# Lo que entra por el puerto del móvil necesita la cookie con la clave. Se consigue escribiendo el PIN en la
# página de entrada (sale sola al abrir la dirección corta) o con el enlace secreto del QR.
_PIN_TXT = {
    "es": {"title": "Entrar desde el móvil", "lead": "Escribe el PIN que aparece en el PC, en <b>Configuración → Ver en el móvil</b>.",
           "go": "Entrar", "note": "Solo hace falta una vez: este móvil lo recordará.",
           "wrong": "PIN incorrecto. Te quedan {n} intentos.", "wrong1": "PIN incorrecto. Te queda 1 intento.",
           "format": "El PIN tiene de 4 a 8 cifras.", "locked": "Demasiados intentos. Espera {m} min y vuelve a probar.",
           "badlink": "Ese enlace ya no vale: se cambió la clave en el PC. Entra con el PIN."},
    "en": {"title": "Sign in from your phone", "lead": "Type the PIN shown on the PC, under <b>Settings → View on your phone</b>.",
           "go": "Sign in", "note": "You only need to do this once: this phone will remember it.",
           "wrong": "Wrong PIN. {n} attempts left.", "wrong1": "Wrong PIN. 1 attempt left.",
           "format": "The PIN has 4 to 8 digits.", "locked": "Too many attempts. Wait {m} min and try again.",
           "badlink": "That link no longer works: the key was changed on the PC. Sign in with the PIN."},
}
_MOB_CSS = """*{box-sizing:border-box}
body{margin:0;min-height:100vh;min-height:100dvh;display:grid;place-items:center;padding:24px 18px;color:#ece6f5;
font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:radial-gradient(120% 70% at 50% 0%,#2a1446 0%,#120a1c 60%) fixed,#120a1c}
main{width:100%;max-width:360px;text-align:center}
img{width:76px;height:76px;filter:drop-shadow(0 0 18px rgba(180,77,255,.45))}
.brand{margin:8px 0 22px;font-weight:800;letter-spacing:.14em;color:#c58cff;font-size:13px}
h1{font-size:22px;margin:0 0 6px}
p{margin:0 0 18px;color:#b9aecb}
b{color:#ece6f5}
input{width:100%;padding:14px 12px;border-radius:14px;border:1px solid #3d2a57;background:#1b1129;color:#fff;
font:700 30px/1.1 ui-monospace,Consolas,monospace;letter-spacing:.3em;text-align:center;outline:none}
input:focus{border-color:#b44dff;box-shadow:0 0 0 3px rgba(180,77,255,.28)}
input::placeholder{color:#5d4a78;letter-spacing:.3em}
button{width:100%;margin-top:12px;padding:14px;border:0;border-radius:14px;background:linear-gradient(180deg,#b955ff,#8e2fe0);
color:#fff;font:700 17px system-ui,sans-serif;cursor:pointer;box-shadow:0 6px 22px rgba(180,77,255,.35)}
button:active{transform:translateY(1px)}
.err{margin:14px 0 0;color:#ff8597;font-weight:600}
.note{margin-top:18px;font-size:13px;color:#8d80a3}
"""
_PIN_PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#120a1c"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="CS2 STATS">
<link rel="manifest" href="/static/manifest.json"><link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">
<link rel="icon" href="/static/favicon.png"><title>CS2 STATS</title>
<style>{css}</style></head><body><main>
<img src="/static/icons/icon-192.png" alt="">
<div class="brand">CS2 STATS</div>
<h1>{title}</h1><p>{lead}</p>
<form method="post" action="/m/pin" autocomplete="off">
<input name="pin" inputmode="numeric" pattern="[0-9 ]*" maxlength="11" placeholder="••••••" aria-label="PIN" autofocus required>
<input type="hidden" name="next" value="{next}">
<button>{go}</button></form>
{err}<p class="note">{note}</p>
</main></body></html>"""


def _pin_page(err="", nxt="/", code=401):
    from html import escape
    from cs2stats import i18n
    lang = i18n.lang()
    t = _PIN_TXT[lang if lang in _PIN_TXT else "es"]
    e = f'<p class="err" role="alert">{escape(err)}</p>' if err else ""
    html = _PIN_PAGE.format(lang=lang, css=_MOB_CSS, title=t["title"], lead=t["lead"], go=t["go"], note=t["note"],
                            err=e, next=escape(nxt, quote=True))
    resp = make_response(html, code)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _safe_next(p):
    p = (p or "/").strip()
    return p if p.startswith("/") and not p.startswith(("//", "/m/", "/api/")) and "\\" not in p else "/"


def _with_mobile_cookie(resp):
    resp.set_cookie(remote.COOKIE, remote.token(), max_age=365 * 86400, httponly=True, samesite="Lax")
    return resp


# Sin cookie se puede ver la página de entrada y lo que el móvil necesita para «Añadir a pantalla de inicio»
_MOBILE_OPEN = ("/static/favicon.png", "/static/manifest.json", "/sw.js")


def _client_ip():
    # Por Tailscale «serve» (HTTPS) las peticiones llegan desde este mismo PC: el móvil va en X-Forwarded-For.
    # Solo se hace caso a esa cabecera si la conexión es local; desde la WiFi no se puede falsear así.
    ip = request.remote_addr or ""
    if ip in ("127.0.0.1", "::1"):
        fwd = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return fwd or ip
    return ip


@app.before_request
def _mobile_gate():
    if not remote.is_remote(request.environ):
        return None
    p = request.path
    if p.startswith("/m/") or p in _MOBILE_OPEN or p.startswith("/static/icons/"):
        return None
    if p == "/gsi":
        abort(403)
    if remote.valid(request.cookies.get(remote.COOKIE)):
        return None
    if p.startswith("/api/") or request.method != "GET":
        return jsonify({"ok": False, "message": "Entra con el PIN"}), 401
    return _pin_page(nxt=_safe_next(request.full_path.rstrip("?")))


@app.after_request
def _mobile_keep(resp):
    # Cada vez que el móvil abre la app se alarga la cookie otro año: no vuelve a pedir el PIN mientras se use
    if request.path == "/" and resp.status_code == 200 and remote.is_remote(request.environ) \
            and remote.valid(request.cookies.get(remote.COOKIE)):
        _with_mobile_cookie(resp)
    return resp


@app.post("/m/pin")
def mobile_pin():
    if not remote.is_remote(request.environ):
        abort(404)
    from cs2stats import i18n
    t = _PIN_TXT.get(i18n.lang(), _PIN_TXT["es"])
    nxt = _safe_next(request.form.get("next"))
    res, wait, left = remote.try_pin(_client_ip(), request.form.get("pin"))
    if res == "ok":
        return _with_mobile_cookie(make_response(redirect(nxt, 303)))
    if res == "locked":
        return _pin_page(t["locked"].replace("{m}", str(max(1, -(-wait // 60)))), nxt, 429)
    if res == "format":
        return _pin_page(t["format"], nxt, 400)
    return _pin_page(t["wrong1"] if left == 1 else t["wrong"].replace("{n}", str(left)), nxt)


@app.post("/m/salir")
def mobile_logout():
    resp = make_response(redirect("/", 303))
    resp.delete_cookie(remote.COOKIE)
    return resp


@app.get("/sw.js")
def mobile_service_worker():
    # Solo en el servidor del móvil: guarda en el móvil lo último que se vio, para abrirlo con el PC apagado
    if not remote.is_remote(request.environ):
        abort(404)
    resp = send_from_directory(Path(app.root_path) / "static", "sw.js", max_age=0)
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


# Candado en casa sin nada externo (cs2stats/certs.py): el móvil instala una vez la autoridad de la app y desde
# entonces https://war-machine.local:3131 tiene candado, que es lo que Safari pide para guardar lo visto.
_CERT_TXT = {
    "es": {"title": "Guardar lo que ves en el móvil",
           "lead": "Para enseñarte tus datos con el PC apagado o sin cobertura, Safari pide una conexión con candado. Esta app crea su propio certificado para tu red de casa: se instala una vez y no usa nada de fuera.",
           "s1h": "Descarga el certificado", "s1btn": "Descargar el certificado",
           "s1": "Safari te preguntará si permites descargar un perfil de configuración: pulsa <b>Permitir</b> y luego <b>Cerrar</b>.",
           "s2h": "Instálalo",
           "s2": "Abre <b>Ajustes</b>: arriba del todo sale <b>Perfil descargado</b>. Pulsa <b>Instalar</b> (te pide el código del iPhone) y otra vez <b>Instalar</b>. Si no sale, está en Ajustes → General → VPN y gestión de dispositivos.",
           "s3h": "Confía en él",
           "s3": "En <b>Ajustes → General → Información</b>, abajo del todo, entra en <b>Ajustes de confianza de certificados</b> y activa <b>{ca}</b>.",
           "s4h": "Comprueba el candado", "check": "Comprobar", "checking": "Comprobando…",
           "ok": "Listo: ya hay candado.",
           "notyet": "Aún no hay candado. Revisa los pasos 2 y 3 y vuelve a comprobarlo; tienes que estar en la WiFi de casa.",
           "open": "Abrir la app con candado",
           "after": "Ahí usa <b>Compartir → Añadir a pantalla de inicio</b> y ábrela siempre desde ese icono. Si tenías un icono de la dirección sin candado, bórralo: ese no guarda nada.",
           "done_t": "Ya tienes el candado",
           "done": "Lo que veas se guarda en este móvil. Añade la app a la pantalla de inicio (<b>Compartir → Añadir a pantalla de inicio</b>) y ábrela siempre desde ese icono.",
           "back": "Abrir la app",
           "and_h": "¿Tienes Android?",
           "and": "Descarga el certificado y ve a <b>Ajustes → Seguridad → Cifrado y credenciales → Instalar un certificado → Certificado de CA</b> (el nombre cambia según el móvil). Elige el archivo descargado.",
           "note": "El certificado solo vale para nombres de casa (.local) y direcciones de red privada: ninguna web de internet puede usarlo. Puedes quitarlo cuando quieras en Ajustes → General → VPN y gestión de dispositivos.",
           "fp": "Huella SHA-256, por si quieres compararla con la de los detalles del perfil:",
           "noca": "El PC no ha podido preparar el certificado. Míralo en el PC, en Configuración → Ver en el móvil."},
    "en": {"title": "Keep what you see on your phone",
           "lead": "To show your data with the PC off or with no signal, Safari needs a connection with a padlock. This app makes its own certificate for your home network: you install it once and nothing outside is used.",
           "s1h": "Download the certificate", "s1btn": "Download the certificate",
           "s1": "Safari will ask whether to allow downloading a configuration profile: tap <b>Allow</b> and then <b>Close</b>.",
           "s2h": "Install it",
           "s2": "Open <b>Settings</b>: <b>Profile Downloaded</b> shows at the top. Tap <b>Install</b> (it asks for your iPhone passcode) and <b>Install</b> again. If it isn't there, look in Settings → General → VPN &amp; Device Management.",
           "s3h": "Trust it",
           "s3": "In <b>Settings → General → About</b>, at the very bottom, open <b>Certificate Trust Settings</b> and turn on <b>{ca}</b>.",
           "s4h": "Check the padlock", "check": "Check", "checking": "Checking…",
           "ok": "Done: the padlock works.",
           "notyet": "No padlock yet. Go over steps 2 and 3 and check again; you need to be on your home Wi-Fi.",
           "open": "Open the app with the padlock",
           "after": "There, use <b>Share → Add to Home Screen</b> and always open it from that icon. If you had an icon for the address without the padlock, delete it: that one doesn't keep anything.",
           "done_t": "You have the padlock",
           "done": "What you see is kept on this phone. Add the app to your Home Screen (<b>Share → Add to Home Screen</b>) and always open it from that icon.",
           "back": "Open the app",
           "and_h": "On Android?",
           "and": "Download the certificate and go to <b>Settings → Security → Encryption &amp; credentials → Install a certificate → CA certificate</b> (names vary by phone). Pick the downloaded file.",
           "note": "The certificate only works for home names (.local) and private network addresses: no internet site can use it. You can remove it any time in Settings → General → VPN &amp; Device Management.",
           "fp": "SHA-256 fingerprint, in case you want to compare it with the one in the profile details:",
           "noca": "The PC couldn't prepare the certificate. Check it on the PC, under Settings → View on your phone."},
}
_CERT_CSS = """main.wide{max-width:420px;text-align:left}
.top{text-align:center}
ol{list-style:none;counter-reset:s;padding:0;margin:4px 0 14px}
ol li{counter-increment:s;position:relative;padding:0 0 20px 44px}
ol li::before{content:counter(s);position:absolute;left:0;top:0;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;
background:#2a1846;border:1px solid #4b3170;color:#d6b3ff;font-weight:700;font-size:14px}
h2{font-size:17px;margin:3px 0 4px}
li p{margin:0 0 10px;font-size:15px}
a.btn{display:block;text-align:center;text-decoration:none;padding:13px;border-radius:14px;background:linear-gradient(180deg,#b955ff,#8e2fe0);
color:#fff;font-weight:700;box-shadow:0 6px 22px rgba(180,77,255,.35)}
button.ghost{margin-top:0;background:#1b1129;border:1px solid #3d2a57;box-shadow:none;color:#ece6f5;font-size:16px}
button[hidden],div[hidden]{display:none}
.ok{color:#7be0a6;font-weight:700}
.bad{color:#ff8597}
.done{padding:14px 16px;border-radius:14px;background:#10241a;border:1px solid #2f6b4a;margin:0 0 16px}
.done h2{color:#7be0a6}
details{margin:0 0 14px;font-size:14px;color:#b9aecb}
summary{cursor:pointer;color:#d6b3ff;margin-bottom:6px}
.note{text-align:left}
.fp{margin-top:-10px;font:12px/1.5 ui-monospace,Consolas,monospace;word-break:break-all;color:#8d80a3}"""
_CERT_PAGE = """<!doctype html><html lang="$lang"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#120a1c"><link rel="icon" href="/static/favicon.png"><title>CS2 STATS</title>
<style>$css</style></head><body><main class="wide">
<div class="top"><img src="/static/icons/icon-192.png" alt=""><div class="brand">CS2 STATS</div><h1>$title</h1></div>
<p>$lead</p>
$body
<p class="note">$note</p>
$fp
</main>$script</body></html>"""
_CERT_JS = """<script>(function(){
var urls = $urls, txt = $txt, host = location.hostname;
var target = urls.filter(function(u){ return new URL(u).hostname === host; })[0] || urls[0];
var st = document.getElementById("st"), chk = document.getElementById("chk"), go = document.getElementById("go");
document.getElementById("open").href = target + "/";
function probe(loud) {
  if (loud) { st.className = ""; st.textContent = txt.checking; chk.disabled = true; }
  var c = new AbortController(), t = setTimeout(function(){ c.abort(); }, 6000);
  fetch(target + "/m/candado", { mode: "no-cors", cache: "no-store", signal: c.signal }).then(function(){
    st.className = "ok"; st.textContent = "\\u2713 " + txt.ok; go.hidden = false; chk.hidden = true;
  }, function(){
    if (loud) { st.className = "bad"; st.textContent = txt.notyet; }
  }).then(function(){ clearTimeout(t); chk.disabled = false; });
}
chk.onclick = function(){ probe(true); };
document.addEventListener("visibilitychange", function(){ if (!document.hidden) probe(false); });
probe(false);
})();</script>"""


@app.get("/certificado")
def mobile_cert_page():
    if not remote.is_remote(request.environ):
        abort(404)
    import json
    from html import escape
    from string import Template
    from cs2stats import certs, i18n
    lang = i18n.lang() if i18n.lang() in _CERT_TXT else "es"
    t = _CERT_TXT[lang]
    home = remote.home_https()
    ca = certs.ca_info()
    script, fp = "", ""
    if remote.is_home_https(request.environ):
        body = f'<div class="done"><h2>✓ {t["done_t"]}</h2><p>{t["done"]}</p></div><a class="btn" href="/">{t["back"]}</a><p></p>'
    elif not (home["running"] and home["addrs"] and ca):
        body = f'<p class="bad">{t["noca"]}</p>'
    else:
        body = f"""<ol>
<li><h2>{t["s1h"]}</h2><p>{t["s1"]}</p><a class="btn" href="/certificado.crt">{t["s1btn"]}</a></li>
<li><h2>{t["s2h"]}</h2><p>{t["s2"]}</p></li>
<li><h2>{t["s3h"]}</h2><p>{t["s3"].replace("{ca}", escape(ca["name"]))}</p></li>
<li><h2>{t["s4h"]}</h2><p id="st" role="status"></p><button class="ghost" id="chk" type="button">{t["check"]}</button>
<div id="go" hidden><a class="btn" id="open" href="/">{t["open"]}</a><p></p><p>{t["after"]}</p></div></li>
</ol>
<details><summary>{t["and_h"]}</summary><p>{t["and"]}</p></details>"""
        script = Template(_CERT_JS).substitute(urls=json.dumps([a["url"] for a in home["addrs"]]),
                                               txt=json.dumps({k: t[k] for k in ("checking", "ok", "notyet")}))
        fp = f'<p class="note">{t["fp"]}</p><p class="fp">{ca["sha256"]}</p>'
    html = Template(_CERT_PAGE).substitute(lang=lang, css=_MOB_CSS + "\n" + _CERT_CSS, title=t["title"], lead=t["lead"],
                                           body=body, note=t["note"], fp=fp, script=script)
    resp = make_response(html)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/certificado.crt")
def mobile_cert_file():
    # La autoridad de la app (solo la parte pública). Safari la abre como «perfil de configuración».
    if not remote.is_remote(request.environ):
        abort(404)
    from cs2stats import certs
    der = certs.ca_der()
    if not der:
        abort(404)
    resp = make_response(der)
    resp.headers["Content-Type"] = "application/x-x509-ca-cert"
    resp.headers["Content-Disposition"] = 'inline; filename="CS2-STATS.crt"'
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/m/candado")
def mobile_padlock():
    # La página /certificado (sin candado) llama aquí por https: si contesta, el móvil ya confía en el certificado
    if not remote.is_home_https(request.environ):
        abort(404)
    resp = make_response("", 204)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/m/<tok>")
def mobile_enter(tok):
    if not remote.is_remote(request.environ):
        abort(404)
    if not remote.valid(tok):
        from cs2stats import i18n
        return _pin_page(_PIN_TXT.get(i18n.lang(), _PIN_TXT["es"])["badlink"])
    return _with_mobile_cookie(make_response(redirect("/")))


# ---------- Niveles y prestigios (cs2stats/xp.py) ----------
@app.get("/api/xp")
def xp_status():
    return jsonify(xp.compute())


# ---------- FACEIT (cs2stats/faceit.py) ----------
@app.get("/api/faceit")
def faceit_panel():
    p = faceit.panel()
    # Al abrir la pestaña, si hace más de 10 minutos de la última lectura, se actualiza por detrás
    prof = faceit.cached_profile()
    stale = True
    if prof and prof.get("fetched_at"):
        try:
            stale = (datetime.now() - datetime.fromisoformat(prof["fetched_at"])).total_seconds() > 600
        except ValueError:
            pass
    if p["has_key"] and stale and request.args.get("auto") and faceit.sync_async():
        p["state"] = faceit.state() | {"running": True}
    return jsonify(p)


# ---------- Visor 3D de skins (cs2stats/visor3d.py): modelo, texturas y shader sacados de tu CS2 ----------
@app.get("/api/visor3d")
def visor3d_status():
    from cs2stats import visor3d
    return jsonify(visor3d.status())


@app.post("/api/visor3d/herramienta")
def visor3d_tool():
    from cs2stats import visor3d
    if remote.is_remote(request.environ):
        return jsonify({"ok": False, "message": "La descarga solo se puede hacer desde el PC"}), 403
    visor3d.download_cli()
    return jsonify({"ok": True})


@app.get("/api/visor3d/catalogo")
def visor3d_catalog():
    from cs2stats import visor3d
    try:
        c = visor3d.catalog("en" if request.args.get("lang") == "en" else "es")
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 500
    return jsonify({"ok": True, "weapons": c["weapons"]})


@app.post("/api/visor3d/preparar")
def visor3d_prepare():
    from cs2stats import visor3d
    b = request.get_json(silent=True) or {}
    j = visor3d.prepare(str(b.get("weapon") or ""), str(b.get("kit") or ""), prefetch=bool(b.get("prefetch")))
    return jsonify({k: v for k, v in j.items() if k in ("state", "step", "error", "manifest")})


@app.get("/api/visor3d/cielos")
def visor3d_skies():
    from cs2stats import visor3d
    return jsonify(visor3d.skies())


@app.get("/api/visor3d/cielo")
def visor3d_sky():
    from cs2stats import visor3d
    try:
        return jsonify({"ok": True, "file": visor3d.sky(request.args.get("id", ""))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/extras")
def visor3d_extras():
    """Pegatinas y llaveros del juego para el editor del visor."""
    from cs2stats import visor3d
    try:
        return jsonify(visor3d.extras_catalog(request.args.get("lang") or "es"))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/visor3d/extras/img")
def visor3d_extras_img():
    from cs2stats import visor3d
    kind = "sticker" if request.args.get("kind") == "sticker" else "keychain"
    ids = [x for x in (request.args.get("ids") or "").split(",") if x.isdigit()]
    try:
        return jsonify(visor3d.extras_images(kind, ids, request.args.get("lang") or "es"))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/visor3d/skin_img")
def visor3d_skin_img():
    from cs2stats import visor3d
    try:
        if request.args.get("warm"):
            visor3d.warm_skin_images()
            return jsonify({})
        return jsonify(visor3d.skin_images([x for x in (request.args.get("keys") or "").split(",") if ":" in x]))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/visor3d/pegatina")
def visor3d_sticker():
    from cs2stats import visor3d
    try:
        return jsonify({"ok": True, **visor3d.sticker_material(request.args.get("id", type=int) or 0)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/ranuras")
def visor3d_slots():
    from cs2stats import visor3d
    try:
        return jsonify({"ok": True, **visor3d.sticker_markup(request.args.get("weapon") or "")})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/llavero")
def visor3d_keychain():
    from cs2stats import visor3d
    try:
        return jsonify({"ok": True, "file": visor3d.keychain_model(request.args.get("id", type=int) or 0)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/inventario")
def visor3d_inventory():
    """Tus armas del inventario de Steam con sus datos exactos, para verlas en el visor."""
    from cs2stats import visor3d
    try:
        return jsonify({"ok": True, **visor3d.visor_inventory(request.args.get("lang") or "es")})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/precio")
def visor3d_price():
    """Precio orientativo del arma montada (skin, desgaste, StatTrak, pegatinas y llavero)."""
    from cs2stats import visor3d
    a = request.args
    try:
        ids = [int(x) for x in (a.get("stickers") or "").split(",") if x.isdigit()]
        return jsonify({"ok": True, **visor3d.market_price(a.get("weapon") or "", a.get("kit") or None,
                                                           a.get("wear", type=float), a.get("st") == "1", ids,
                                                           a.get("kc", type=int))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.post("/api/visor3d/precios")
def visor3d_prices():
    """Precios «desde» de las tarjetas del buscador de skins."""
    from cs2stats import visor3d
    keys = [str(k) for k in ((request.get_json(silent=True) or {}).get("keys") or []) if ":" in str(k)]
    try:
        return jsonify({"ok": True, "prices": visor3d.skin_prices(keys)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/inspeccion")
def visor3d_inspect():
    """Primera persona: animación de inspeccionar del arma y los brazos."""
    from cs2stats import visor3d
    try:
        c = visor3d.inspect_clip(request.args.get("weapon") or "")
        return jsonify({"ok": True, "clip": c["file"], "arms": visor3d.arms_model()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/api/visor3d/stattrak")
def visor3d_stattrak():
    """Contador StatTrak de un arma: su modelo y dónde va (anclajes del arma)."""
    from cs2stats import visor3d
    try:
        a = visor3d.weapon_attachments(request.args.get("weapon") or "")
        if not any(k.startswith("stattrak") for k in a["att"]):
            return jsonify({"ok": False, "error": "esta arma no lleva StatTrak"})
        return jsonify({"ok": True, "file": visor3d.stattrak_model(a["knife"]), "att": a["att"]})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.get("/visor3d/f/<path:rel>")
def visor3d_file(rel):
    from flask import send_file
    from cs2stats import visor3d
    p = visor3d.file_path(rel)
    if not p:
        abort(404)
    return send_file(p, max_age=86400)


@app.post("/api/faceit/key")
def faceit_key():
    if remote.is_remote(request.environ):
        return jsonify({"ok": False, "message": "La clave solo se puede cambiar desde el PC"}), 403
    body = request.get_json(silent=True) or {}
    if body.get("remove"):
        faceit.set_key("")
        return jsonify({"ok": True, "message": "Clave de FACEIT borrada"})
    k = (body.get("key") or "").strip()
    if not k or len(k) < 20 or any(c.isspace() for c in k):
        return jsonify({"ok": False, "message": "Esa clave no parece válida: copia la clave «Server side» entera"}), 400
    try:
        faceit._get("/games/" + faceit.GAME, key=k)   # comprobar la clave antes de guardarla
    except faceit.FaceitError as e:   # una clave mal formada da 400; una que no existe, 401
        return jsonify({"ok": False, "message": faceit.BAD_KEY if e.code in (400, 401, 403) else str(e)}), 400
    faceit.set_key(k)
    faceit.sync_async()
    return jsonify({"ok": True, "message": "Clave guardada: buscando tu perfil y tus partidas de FACEIT…"})


@app.post("/api/faceit/sync")
def faceit_sync():
    if not faceit.api_key():
        return jsonify({"ok": False, "message": "Primero pon tu clave de la API de FACEIT"}), 400
    started = faceit.sync_async()
    return jsonify({"ok": True, "message": "Sincronizando con FACEIT…" if started else "Ya se está sincronizando"})


@app.post("/api/xp/reset")
def xp_reset():
    """Reinicia los niveles (o deshace el último reinicio). Exige confirmación: la web pregunta dos veces."""
    body = request.get_json(silent=True) or {}
    if body.get("undo"):
        ok = xp.reset(undo=True)
        return jsonify({"ok": ok, "message": "Reinicio deshecho: recuperas tu nivel anterior" if ok else "No hay ningún reinicio que deshacer"}), 200 if ok else 400
    if body.get("confirm") != "REINICIAR":
        return jsonify({"ok": False, "message": "Falta la confirmación"}), 400
    xp.reset()
    return jsonify({"ok": True, "message": "Niveles reiniciados: vuelves al nivel 1"})


@app.post("/api/logros/reset")
def logros_reset():
    """Reinicia los logros (o deshace el último reinicio). Exige confirmación: la web pregunta dos veces."""
    body = request.get_json(silent=True) or {}
    if body.get("undo"):
        ok = logros.reset(undo=True)
        return jsonify({"ok": ok, "message": "Reinicio deshecho: recuperas tus logros" if ok else "No hay ningún reinicio que deshacer"}), 200 if ok else 400
    if body.get("confirm") != "REINICIAR":
        return jsonify({"ok": False, "message": "Falta la confirmación"}), 400
    logros.reset()
    return jsonify({"ok": True, "message": "Logros reiniciados: empiezas de cero"})


# ---------- Logros (cs2stats/logros.py) ----------
@app.get("/api/achievements")
def achievements():

    return jsonify(logros.refresh())


@app.post("/api/achievements")
def achievements_set():

    body = request.get_json(silent=True) or {}
    if body.get("seen"):
        logros.mark_seen()
    if "notify" in body:
        logros.set_notify(bool(body["notify"]))
    return jsonify(ok=True, notify=logros.notify_on())


@app.get("/api/remote")
def remote_status():
    return jsonify(remote.status(here=remote.is_remote(request.environ), fresh=bool(request.args.get("ts"))))


@app.get("/api/movil/sync-list")
def movil_sync_list():
    """Lo que el móvil se guarda al sincronizar (cs2stats/movil.py). Las claves, solo al móvil y si está activado."""
    from cs2stats import movil
    out = movil.sync_list()
    if not remote.is_remote(request.environ):
        out["keys"] = None
    resp = jsonify(out)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/movil")
def movil_get():
    from cs2stats import faceit, leetify, movil
    return jsonify({"keys": movil.keys_enabled(), "faceit": bool(faceit.api_key()), "leetify": bool(leetify.key())})


@app.post("/api/movil")
def movil_set():
    if remote.is_remote(request.environ):
        return jsonify({"ok": False, "message": "Solo se puede cambiar desde el PC"}), 403
    from cs2stats import movil
    b = request.get_json(silent=True) or {}
    if "keys" in b:
        movil.set_keys_enabled(bool(b["keys"]))
    return movil_get()


@app.post("/api/remote")
def remote_toggle():
    if remote.is_remote(request.environ):
        abort(403)  # solo desde el PC
    body = request.get_json(silent=True) or {}
    if body.get("new_key"):
        remote.new_token()
    if body.get("pin_random"):
        remote.set_pin()
    elif "pin" in body:
        p = "".join(str(body["pin"] or "").split())
        if not remote.valid_pin_format(p):
            return jsonify({"ok": False, "message": "El PIN tiene que tener de 4 a 8 cifras"}), 400
        remote.set_pin(p)
    if "on" in body:
        remote.set_enabled(app, bool(body["on"]))
    if "ts_https" in body:   # botón de Configuración → Ver en el móvil → Fuera de casa
        return jsonify(remote.set_https(bool(body["ts_https"])) | {"status": remote.status()})
    return jsonify(remote.status())


# ---------- Una cuenta cada vez ----------
# Las páginas (peticiones GET a /api/) solo ven las partidas de la cuenta elegida arriba (db.py). Importar,
# GSI y el resto de trabajos de fondo siguen viendo todas para no duplicar ni perder partidas.
@app.before_request
def _account_scope():
    db.scoped(request.path.startswith("/api/") and (request.method == "GET" or request.path in ("/api/money/reset", "/api/xp/reset", "/api/logros/reset")))


@app.teardown_request
def _account_scope_end(_exc=None):
    db.scoped(False)


def _acc_key(k):
    return f"{k}:{db.active_account() or ''}"


# ---------- Filtros ----------
def _where():
    w, a = ["status='finished'"], []
    mode = request.args.get("mode")
    if mode:
        w.append("mode=?"); a.append(mode)
    mp = request.args.get("map")
    if mp:
        w.append("map=?"); a.append(mp)
    sql = " AND ".join(w)
    last = request.args.get("last", type=int)
    if last:
        sql = f"id IN (SELECT id FROM matches WHERE {sql} ORDER BY played_at DESC LIMIT {int(last)})"
        a = a
    return sql, a


def _agg(where, args):
    return db.q1(f"""
        SELECT COUNT(*) matches,
               SUM(result='W') wins, SUM(result='L') losses, SUM(result='T') ties,
               SUM(kills) kills, SUM(deaths) deaths, SUM(assists) assists,
               SUM(CASE WHEN damage IS NOT NULL THEN damage END) dmg,
               SUM(CASE WHEN damage IS NOT NULL THEN rounds END) dmg_rounds,
               SUM(CASE WHEN hs_kills IS NOT NULL THEN hs_kills END) hs,
               SUM(CASE WHEN hs_kills IS NOT NULL THEN kills END) hs_base,
               SUM(kast_rounds) kast, SUM(CASE WHEN kast_rounds IS NOT NULL THEN rounds END) kast_rounds_base,
               SUM(kast_rounds IS NOT NULL) kast_n,
               AVG(rating) rating, SUM(mvps) mvps, SUM(rounds) rounds,
               SUM(k3) k3, SUM(k4) k4, SUM(k5) k5,
               SUM(opening_kills) ok, SUM(opening_deaths) od,
               SUM(utility_damage) util,
               SUM(money_earned) m_earned, SUM(money_spent) m_spent, SUM(money_spent IS NOT NULL) m_n
        FROM matches WHERE {where}""", args)


def _kpis(a):
    def div(x, y, mul=1.0, nd=2):
        return round(mul * x / y, nd) if x is not None and y else None
    return {
        "matches": a["matches"], "wins": a["wins"] or 0, "losses": a["losses"] or 0, "ties": a["ties"] or 0,
        "winrate": div(a["wins"] or 0, a["matches"], 100, 1),
        "kd": div(a["kills"], a["deaths"] or None),
        "kills": a["kills"], "deaths": a["deaths"], "assists": a["assists"],
        "adr": div(a["dmg"], a["dmg_rounds"], 1, 1),
        "hs": div(a["hs"], a["hs_base"], 100, 1),
        "kast": div(a["kast"], a["kast_rounds_base"], 100, 1),
        "rating": round(a["rating"], 2) if a["rating"] else None,
        "mvps": a["mvps"], "rounds": a["rounds"],
        "k3": a["k3"], "k4": a["k4"], "k5": a["k5"],
        "opening": div(a["ok"], (a["ok"] or 0) + (a["od"] or 0), 100, 1),
        "detail_n": a["kast_n"] or 0,  # partidas con demo (KAST, duelos iniciales)
        # Dinero del juego (solo partidas registradas en vivo)
        "money": {"earned": a["m_earned"] or 0, "spent": a["m_spent"] or 0,
                  "total": (a["m_earned"] or 0) - (a["m_spent"] or 0), "matches": a["m_n"] or 0},
    }


def premier_seasons():
    """Inicio de cada temporada Premier en tu historial.

    csstats da el rating final de cada temporada; la siguiente empieza en la primera
    partida Premier posterior a la última que terminó con ese rating.
    """
    raw = db.get_setting(_acc_key("csstats_profile"))
    if not raw:
        return []
    prof = json.loads(raw)
    seasons = sorted(prof.get("premier_seasons") or [], key=lambda s: s["season"])
    rows = db.q("SELECT played_at, premier_old, premier_new FROM matches WHERE mode='premier' ORDER BY played_at")
    out, pos = [], 0
    for s in seasons:
        hits = [i for i in range(pos, len(rows) - 1) if rows[i]["premier_new"] == s["final"]]
        # Preferimos el rating final seguido de partidas de calibración (sin rating previo)
        reset = [i for i in hits if rows[i + 1]["premier_old"] is None]
        last = (reset or hits or [None])[0]
        if last is None:
            continue
        # la temporada s termina en `last`; la siguiente empieza en la próxima partida
        out.append({"season": s["season"] + 1, "start": rows[last + 1]["played_at"]})
        pos = last + 1
    if seasons and rows:
        out.insert(0, {"season": seasons[0]["season"], "start": rows[0]["played_at"]})
    return out


@app.get("/api/summary")
def summary():
    where, args = _where()
    kpis = _kpis(_agg(where, args))
    maps = db.q(f"""SELECT map, COUNT(*) n, SUM(result='W') w, SUM(kills) k, SUM(deaths) d,
                    SUM(CASE WHEN damage IS NOT NULL THEN damage END) dmg,
                    SUM(CASE WHEN damage IS NOT NULL THEN rounds END) dr, AVG(rating) rating
                    FROM matches WHERE {where} GROUP BY map ORDER BY n DESC""", args)
    for m in maps:
        m["winrate"] = round(100 * (m["w"] or 0) / m["n"], 1)
        m["kd"] = round(m["k"] / m["d"], 2) if m["d"] else None
        m["adr"] = round(m["dmg"] / m["dr"], 1) if m["dr"] else None
        m["rating"] = round(m["rating"], 2) if m["rating"] else None
    weapons = db.q(f"""SELECT weapon, SUM(kills) kills, SUM(hs) hs, SUM(shots) shots, SUM(hits) hits
                       FROM weapon_kills WHERE match_id IN (SELECT id FROM matches WHERE {where})
                       GROUP BY weapon HAVING SUM(kills) > 0 ORDER BY kills DESC LIMIT 12""", args)
    for w in weapons:
        w["acc"] = round(100 * w["hits"] / w["shots"], 1) if w["shots"] else None
    trend = db.q(f"""SELECT id, played_at, map, result, kills, deaths, rating,
                     CASE WHEN damage IS NOT NULL AND rounds>0 THEN ROUND(1.0*damage/rounds,1) END adr,
                     premier_new FROM matches WHERE {where} ORDER BY played_at""", args)
    premier = db.q1("""SELECT premier_new, premier_old, played_at FROM matches
                       WHERE premier_new IS NOT NULL ORDER BY played_at DESC LIMIT 1""")
    return jsonify({"kpis": kpis, "maps": maps, "weapons": weapons, "trend": trend, "premier": premier,
                    "seasons": premier_seasons(),
                    "filters": {
                        "modes": [r["mode"] for r in db.q("SELECT DISTINCT mode FROM matches WHERE status='finished' AND mode IS NOT NULL")],
                        "maps": [r["map"] for r in db.q("SELECT DISTINCT map FROM matches WHERE status='finished' AND map IS NOT NULL ORDER BY map")],
                    }})


@app.get("/api/sessions")
def sessions_stats():
    from cs2stats import sessions
    where, args = _where()
    return jsonify(sessions.analyze(where, args))


@app.get("/api/replay/matches")
def replay_matches():
    """Partidas con repetición 2D: ya construida o con la demo todavía en disco."""
    from cs2stats import replay
    out = []
    for m in db.q("""SELECT id, map, mode, played_at, my_score, enemy_score, result, demo_file FROM matches
                     WHERE demo_file IS NOT NULL ORDER BY played_at DESC"""):
        ready = replay.available(m["id"])
        if ready or (m["demo_file"] and Path(m["demo_file"]).exists()):
            st = replay.status.get(m["id"])
            out.append({k: m[k] for k in ("id", "map", "mode", "played_at", "my_score", "enemy_score", "result")}
                       | {"ready": ready, "building": st == "building", "error": st if st and st.startswith("error") else None})
    return jsonify(out)


@app.get("/api/replay/<int:mid>")
def replay_meta(mid):
    from cs2stats import replay
    if replay.available(mid):
        return jsonify({"ready": True, **replay.summary(mid)})
    st = replay.status.get(mid)
    if st and st.startswith("error"):
        return jsonify({"ready": False, "error": st[7:]})
    replay.ensure_async(mid)
    return jsonify({"ready": False, "building": True})


@app.get("/api/replay/<int:mid>/round/<int:n>")
def replay_round(mid, n):
    from cs2stats import replay
    if not replay.available(mid):
        abort(404)
    try:
        rd = replay.round_data(mid, n)
    except KeyError:
        abort(404)
    # Probabilidad de que gane el CT en cada momento (el modelo del Rating 3.0): la cinta de la línea de tiempo
    out = dict(rd)
    try:
        from cs2stats import winprob
        d = replay.load(mid)
        pts, _, _ = winprob.round_states(rd, d["weapons"], winprob.MAP_D.get(d.get("map"), 0.0))
        out["wp"] = [[p["t"], round(100 * p["p"], 1)] for p in pts]
    except Exception as e:
        print("[replay] sin probabilidad de victoria:", e)
    return jsonify(out)


# ---------- Análisis (mejores momentos, post-partida, granadas) y estadísticas nuevas ----------
@app.get("/api/analysis/highlights")
def analysis_highlights():
    from cs2stats import analysis
    where, args = _where()
    return jsonify(analysis.highlights(where, args))


@app.get("/api/jugadas")
def jugadas_buscar():
    """Buscador de jugadas (Análisis): filtros comunes (modo, mapa, últimas N) y los suyos."""
    from cs2stats import jugadas
    where, args = _where()
    a = request.args
    f = {k: a.get(k) for k in ("who", "tipo", "weapon", "side", "econ", "res", "q", "mid", "sort", "limit", "offset", "since", "until")}
    f["det"] = [x for x in (a.get("det") or "").split(",") if x]
    return jsonify(jugadas.search(where, args, f))


@app.get("/api/analysis/mistakes")
def analysis_mistakes():
    from cs2stats import coach
    where, args = _where()
    return jsonify(coach.mistakes(where, args))


@app.get("/api/analysis/training")
def analysis_training():
    from cs2stats import coach
    where, args = _where()
    return jsonify(coach.training(where, args))


@app.get("/api/analysis/economy-rounds")
def analysis_economy_rounds():
    from cs2stats import coach
    where, args = _where()
    return jsonify(coach.economy_rounds(where, args, request.args.get("id", type=int)))


@app.get("/api/analysis/postmatch")
def analysis_postmatch():
    from cs2stats import analysis
    return jsonify(analysis.postmatch(request.args.get("id", type=int)))


@app.get("/api/analysis/grenades")
def analysis_grenades():
    from cs2stats import analysis
    where, args = _where()
    return jsonify(analysis.grenades(where, args))


@app.get("/api/analysis/level")
def analysis_level():
    """Tu juego frente al de cada rango de Premier (hexágono, estadísticas, mira y zonas de impacto)."""
    from cs2stats import nivel
    where, args = _where()
    return jsonify(nivel.level(where, args, request.args.get("band", type=int)))


@app.get("/api/analysis/advantage")
def analysis_advantage():
    from cs2stats import nivel
    where, args = _where()
    return jsonify(nivel.advantage(where, args))


@app.get("/api/discord")
def discord_get():
    from cs2stats import discord
    return jsonify(discord.status())


@app.post("/api/discord")
def discord_set():
    """Guarda (o borra, con "") el webhook y la opción de resumen automático."""
    from cs2stats import discord
    b = request.get_json(silent=True) or {}
    try:
        return jsonify(discord.configure(b.get("webhook"), b.get("auto")))
    except discord.DiscordError as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/discord/rpc")
def discord_rpc_get():
    from cs2stats import discord_rpc
    return jsonify(discord_rpc.status())


@app.post("/api/discord/rpc")
def discord_rpc_set():
    if remote.is_remote(request.environ):
        return jsonify({"ok": False, "message": "Solo se puede cambiar desde el PC"}), 403
    from cs2stats import discord_rpc
    b = request.get_json(silent=True) or {}
    try:
        if b.get("test"):
            return jsonify(discord_rpc.test())
        return jsonify({"ok": True, **discord_rpc.configure(b)})
    except ValueError as e:
        return jsonify({"ok": False, "message": str(e)}), 400


@app.post("/api/discord/send")
def discord_send():
    """Envía lo que pidió el usuario: una imagen subida (tarjetas), un archivo guardado (clips) o una partida."""
    from cs2stats import discord
    try:
        if request.files.get("file"):
            f = request.files["file"]
            data = f.read(discord.MAX_BYTES + 1)
            if not (f.mimetype or "").startswith("image/"):
                return jsonify({"error": "Solo imágenes"}), 400
            discord.send_bytes(data, f.filename or "imagen.png", f.mimetype, request.form.get("text", ""))
            return jsonify({"ok": True})
        b = request.get_json(silent=True) or {}
        if b.get("test"):
            discord.test()
            return jsonify({"ok": True})
        if b.get("match"):
            discord.send_match(int(b["match"]), b.get("text", ""))
            return jsonify({"ok": True})
        if b.get("path"):
            r = discord.send_file(b["path"], b.get("text", ""))
            return jsonify({"ok": True, "compressed": r["compressed"]})
        return jsonify({"error": "Nada que enviar"}), 400
    except discord.DiscordError as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/replay/<int:mid>/notes")
def replay_notes_get(mid):
    """Dibujos y notas de la Replay 2D de una partida (todas las rondas)."""
    from cs2stats import notas
    return jsonify(notas.for_match(mid))


@app.post("/api/replay/<int:mid>/notes")
def replay_notes_add(mid):
    from cs2stats import notas
    b = request.get_json(silent=True) or {}
    try:
        return jsonify(notas.add(mid, b.get("round"), b.get("kind"), b.get("tick"), b.get("data")))
    except (ValueError, KeyError, TypeError, IndexError) as e:
        return jsonify({"error": str(e) or "datos no válidos"}), 400


@app.patch("/api/replay/notes/<int:nid>")
def replay_notes_edit(nid):
    from cs2stats import notas
    b = request.get_json(silent=True) or {}
    try:
        r = notas.edit(nid, b.get("data"), b.get("tick"))
    except (ValueError, KeyError, TypeError, IndexError) as e:
        return jsonify({"error": str(e) or "datos no válidos"}), 400
    return (jsonify(r), 200) if r else (jsonify({"error": "no existe"}), 404)


@app.delete("/api/replay/notes/<int:nid>")
def replay_notes_del(nid):
    from cs2stats import notas
    notas.delete(nid)
    return jsonify({"ok": True})


@app.delete("/api/replay/<int:mid>/notes")
def replay_notes_clear(mid):
    """Borra las marcas de una ronda (?round=N; &drawings=1 deja las notas de texto)."""
    from cs2stats import notas
    notas.clear(mid, request.args.get("round", type=int) or 0, request.args.get("drawings") == "1")
    return jsonify({"ok": True})


@app.get("/api/wrapped")
def wrapped_get():
    """Resumen del año (Extras → Tu año en CS2)."""
    from cs2stats import wrapped
    return jsonify(wrapped.build(request.args.get("year", type=int)))


@app.get("/api/analysis/estilo")
def analysis_estilo():
    """Estilo de juego: tus 14 rasgos frente a los profesionales de demos\\pro y a quién te pareces."""
    from cs2stats import estilo
    where, args = _where()
    return jsonify(estilo.profile(where, args))


@app.get("/api/analysis/roles")
def analysis_roles():
    from cs2stats import nivel
    where, args = _where()
    return jsonify(nivel.roles(where, args))


@app.get("/api/stats/maps")
def stats_maps():
    from cs2stats import analysis
    return jsonify(analysis.maps_veto(request.args.get("mode") or None))


@app.get("/api/stats/forecast")
def stats_forecast():
    from cs2stats import analysis
    return jsonify(analysis.premier_forecast())


@app.get("/api/stats/teammates")
def stats_teammates():
    from cs2stats import analysis
    where, args = _where()
    return jsonify(analysis.teammates(where, args, importer.my_ids()))


@app.get("/api/stats/compare")
def stats_compare():
    """Dos periodos (fechas AAAA-MM-DD, ambas incluidas) con los filtros de modo y mapa."""
    from datetime import date as _d, timedelta as _td
    base, a = ["status='finished'"], []
    for k in ("mode", "map"):
        if request.args.get(k):
            base.append(f"{k}=?"); a.append(request.args[k])
    out = {}
    for p in ("a", "b"):
        try:
            f = _d.fromisoformat(request.args[p + "_from"]); t = _d.fromisoformat(request.args[p + "_to"])
        except (KeyError, ValueError):
            return jsonify({"error": "Fechas no válidas"}), 400
        w = " AND ".join(base + ["played_at >= ?", "played_at < ?"])
        args = a + [f.isoformat(), (t + _td(days=1)).isoformat()]
        out[p] = {"from": f.isoformat(), "to": t.isoformat(), **_kpis(_agg(w, args))}
        best = db.q1(f"SELECT map, COUNT(*) n FROM matches WHERE {w} GROUP BY map ORDER BY n DESC LIMIT 1", args)
        prem = db.q(f"SELECT premier_old, premier_new FROM matches WHERE {w} AND premier_new IS NOT NULL ORDER BY played_at", args)
        out[p]["top_map"] = best["map"] if best else None
        out[p]["premier_delta"] = (prem[-1]["premier_new"] - (prem[0]["premier_old"] or prem[0]["premier_new"])) if prem else None
    return jsonify(out)


@app.get("/api/tilt")
def tilt_get():
    from cs2stats import analysis
    return jsonify(analysis.tilt_state())


@app.post("/api/tilt")
def tilt_set():
    from cs2stats import analysis
    b = request.get_json(silent=True) or {}
    if "enabled" in b:
        db.set_setting("tilt_enabled", "1" if b["enabled"] else "0")
    for k, lo, hi in (("losses", 2, 10), ("drop", 100, 3000)):
        if k in b:
            try:
                db.set_setting("tilt_" + k, str(max(lo, min(hi, int(b[k])))))
            except (TypeError, ValueError):
                pass
    return jsonify({"ok": True, **analysis.tilt_state()})


@app.get("/api/extras/zones")
def extras_zones():
    from cs2stats import extras
    where, args = _where()
    return jsonify(extras.zones(where, args, request.args.get("zmap")))


@app.get("/api/extras/aim")
def extras_aim():
    from cs2stats import extras
    where, args = _where()
    return jsonify(extras.aim_trend(where, args))


@app.get("/api/goals")
def goals_get():
    from cs2stats import extras
    return jsonify(extras.goals())


@app.post("/api/goals")
def goals_save():
    from cs2stats import extras
    extras.save_goals((request.get_json(silent=True) or {}).get("goals", []))
    return jsonify(extras.goals())


@app.get("/api/autostart")
def autostart_get():
    from cs2stats import autostart
    return jsonify(autostart.status())


@app.post("/api/autostart")
def autostart_set():
    from cs2stats import autostart
    body = request.get_json(silent=True) or {}
    if "browser" in body:
        try:
            mode = autostart.set_browser_mode(body["browser"])
        except ValueError as e:
            return jsonify({"ok": False, "message": str(e)}), 400
        msg = {"close": "Se abrirá la página al cerrar CS2", "open": "Se abrirá la página al abrir CS2",
               "never": "No se abrirá la página sola"}[mode]
        return jsonify({"ok": True, **autostart.status(), "message": msg})
    on = bool(body.get("enabled"))
    try:
        st = autostart.enable() if on else autostart.disable()
        return jsonify({"ok": True, **st, "message": "La app se abrirá sola al arrancar CS2" if on else "Arranque automático desactivado"})
    except Exception as e:
        return jsonify({"ok": False, "message": f"No se pudo cambiar: {e}"}), 500


@app.get("/api/utils")
def utils_status():
    from cs2stats import utils_extra as u
    return jsonify({"notify": u.notifications_on(), "backups": u.list_backups(), "last_backup": db.get_setting("last_backup"),
                    "backup_dir": str(u.backup_dir() or ""), "db_path": str(config.DB_PATH), "alerts": u.alerts(), "items": u.inventory_items()})


@app.post("/api/utils/notify")
def utils_notify():
    from cs2stats import utils_extra as u
    body = request.get_json(silent=True) or {}
    if "enabled" in body:
        db.set_setting("notify_enabled", "1" if body["enabled"] else "0")
    if body.get("test"):
        ok = u.notify("CS2 STATS", "Así te avisaré cuando tu partida esté lista o salte una alerta de precio.", force=True)
        return jsonify({"ok": ok, "message": "Notificación de prueba enviada" if ok else "No se pudo mostrar la notificación"})
    return jsonify({"ok": True})


@app.post("/api/utils/backup")
def utils_backup():
    from cs2stats import saves, utils_extra as u
    import sqlite3
    import subprocess
    try:
        if u.backup_dir() is None:   # la primera vez se elige la carpeta (no hay ninguna por defecto)
            if saves.choose_folder("backups", first=True) is None:
                return jsonify({"ok": False, "cancelled": True, "message": "No se ha hecho la copia"})
        r = u.make_backup()
    except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as e:
        return jsonify({"ok": False, "message": f"No se pudo hacer la copia: {e}"}), 500
    return jsonify({"ok": True, "message": f"Copia guardada en {u.backup_dir()}: {r['name']}", **r})


@app.get("/api/utils/backup/<name>")
def utils_backup_download(name):
    from cs2stats import utils_extra as u
    p = u.backup_path(name)
    if not p:
        abort(404)
    return send_from_directory(p.parent, p.name, as_attachment=True)


@app.post("/api/utils/alerts")
def utils_alert_add():
    from cs2stats import utils_extra as u
    b = request.get_json(silent=True) or {}
    try:
        u.add_alert(b.get("item"), b.get("cond"), b.get("price"))
        return jsonify({"ok": True, "message": "Alerta creada"})
    except (ValueError, TypeError) as e:
        return jsonify({"ok": False, "message": str(e)}), 400


@app.delete("/api/utils/alerts/<int:aid>")
def utils_alert_del(aid):
    from cs2stats import utils_extra as u
    u.delete_alert(aid)
    return jsonify({"ok": True})


@app.post("/api/utils/alerts/check")
def utils_alert_check():
    from cs2stats import utils_extra as u
    try:
        n = u.check_alerts()
        return jsonify({"ok": True, "message": f"Precios revisados · {n} alerta(s) cumplida(s)" if n else "Precios revisados · ninguna alerta se cumple todavía"})
    except Exception as e:
        return jsonify({"ok": False, "message": f"No se pudieron consultar los precios: {e}"}), 502


@app.get("/api/extras/duels")
def extras_duels():
    from cs2stats import extras
    where, args = _where()
    return jsonify(extras.duels(where, args))


@app.get("/api/extras/economy")
def extras_economy():
    from cs2stats import extras
    where, args = _where()
    return jsonify(extras.economy(where, args))


@app.get("/api/money")
def money_total():
    """Dinero de partida acumulado de TODAS tus partidas registradas en vivo.

    Incluye la partida que estés jugando y las que se quedaron a medias (desconexión),
    y no depende de los filtros de la página.
    """
    a = db.q1("""SELECT COALESCE(SUM(money_earned), 0) earned, COALESCE(SUM(money_spent), 0) spent,
                        COUNT(*) n, SUM(status='live') live
                 FROM matches WHERE money_spent IS NOT NULL OR money_earned IS NOT NULL""")
    # Reinicio del contador: no se borra nada, se resta lo que había en el momento de reiniciar
    base = json.loads(db.get_setting(_acc_key("money_baseline")) or "null") or {"earned": 0, "spent": 0, "n": 0, "at": None}
    earned, spent = a["earned"] - base["earned"], a["spent"] - base["spent"]
    return jsonify({"earned": earned, "spent": spent, "total": earned - spent,
                    "matches": max(0, a["n"] - base["n"]), "live": bool(a["live"]), "reset_at": base["at"],
                    "can_undo": bool(db.get_setting(_acc_key("money_baseline_prev")))})


@app.post("/api/money/reset")
def money_reset():
    """Pone GANADO/GASTADO/TOTAL a 0. Exige confirmación explícita (la web pide estar seguro dos veces)."""
    body = request.get_json(silent=True) or {}
    if body.get("undo"):
        prev = db.get_setting(_acc_key("money_baseline_prev"))
        if prev is None:
            return jsonify({"ok": False, "message": "No hay ningún reinicio que deshacer"}), 400
        db.set_setting(_acc_key("money_baseline"), prev)
        db.ex("DELETE FROM settings WHERE key=?", (_acc_key("money_baseline_prev"),))
        return jsonify({"ok": True, "message": "Reinicio deshecho: vuelves a ver el acumulado anterior"})
    if body.get("confirm") != "REINICIAR":
        return jsonify({"ok": False, "message": "Falta la confirmación"}), 400
    a = db.q1("""SELECT COALESCE(SUM(money_earned), 0) earned, COALESCE(SUM(money_spent), 0) spent, COUNT(*) n
                 FROM matches WHERE money_spent IS NOT NULL OR money_earned IS NOT NULL""")
    db.set_setting(_acc_key("money_baseline_prev"), db.get_setting(_acc_key("money_baseline")) or "null")
    db.set_setting(_acc_key("money_baseline"), json.dumps({"earned": a["earned"], "spent": a["spent"], "n": a["n"],
                                                 "at": datetime.now().isoformat(timespec="seconds")}))
    return jsonify({"ok": True, "message": "Contador de dinero a 0"})


@app.get("/api/processing")
def processing():
    from cs2stats import pipeline
    return jsonify(pipeline.last_match_progress())


@app.get("/api/matches")
def matches():
    where, args = _where()
    if request.args.get("all"):
        where = where.replace("status='finished'", "1=1")
    return jsonify(db.q(f"SELECT * FROM matches WHERE {where} OR status='live' ORDER BY played_at DESC", args))


@app.get("/api/match/<int:mid>")
def match(mid):
    m = db.q1("SELECT * FROM matches WHERE id=?", (mid,))
    if not m:
        abort(404)
    return jsonify({
        "match": m,
        "players": db.q("SELECT * FROM match_players WHERE match_id=? ORDER BY my_team DESC, rating DESC", (mid,)),
        "rounds": db.q("SELECT * FROM rounds WHERE match_id=? ORDER BY num", (mid,)),
        "weapons": db.q("SELECT * FROM weapon_kills WHERE match_id=? ORDER BY kills DESC", (mid,)),
    })


@app.get("/api/match/<int:mid>/spatial")
def match_spatial(mid):
    try:
        data = importer.spatial_for(mid)
    except Exception as e:
        return jsonify(error=str(e)), 500
    if not data:
        return jsonify(error="Esta partida no tiene demo ni datos en vivo: descarga su demo en CS2 (Ver → Tus partidas) y se importará sola."), 404
    return jsonify(data)


@app.get("/api/heat")
def heat_all():
    """Partidas con mapa de calor (para elegir una) + evolución de tu puntería partida a partida."""
    rows = db.q("""SELECT id, map, played_at, result, my_score, enemy_score, my_steamid, rating, status, mode,
                          CASE WHEN demo_file IS NOT NULL THEN 'demo' ELSE 'gsi' END kind
                   FROM matches
                   WHERE demo_file IS NOT NULL OR id IN (SELECT DISTINCT match_id FROM gsi_events)
                   ORDER BY played_at DESC""")
    out = {"matches": [], "aim": []}
    for m in rows:
        try:
            s = importer.spatial_for(m["id"])
        except Exception:
            s = None
        if not s:
            continue
        base = {k: m[k] for k in ("id", "map", "played_at", "result", "my_score", "enemy_score", "rating",
                                  "kind", "status", "mode")}
        out["matches"].append(base)
        a = s["aim"].get(m["my_steamid"])
        if a:
            out["aim"].append({**base, **a})
    return jsonify(out)


@app.get("/api/news")
def news_feed():
    from cs2stats import news
    out = {"version": news.version_info(), "refreshed": news.last_refresh(), "every_hours": 6}
    try:
        out["news"] = news.news()
    except Exception as e:
        out["news"], out["error"] = [], f"No se pudieron cargar las noticias de Steam: {e}"
    return jsonify(out)


@app.get("/api/marketcap")
def market_cap():
    from cs2stats import news
    return jsonify(news.marketcap(force=request.args.get("force") == "1", source=request.args.get("source")))


@app.post("/api/marketcap/import")
def market_cap_import():
    """Historial de Pricempire: archivo .json subido o el JSON en el cuerpo de la petición."""
    from cs2stats import news
    f = request.files.get("file")
    raw = f.read() if f else request.get_data()
    try:
        return jsonify(news.import_pricempire(json.loads(raw)))
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)}), 400


@app.get("/api/weapon-icon/<name>")
def weapon_icon(name):
    from cs2stats import radar
    if not name.replace("_", "").isalnum():
        abort(400)
    svg = radar.weapon_icon(name, alias=request.args.get("item") != "1")
    if not svg:
        abort(404)
    r = app.response_class(svg, mimetype="image/svg+xml")
    r.headers["Cache-Control"] = "max-age=604800"
    return r


@app.get("/api/radar/<map_name>")
def radar_image(map_name):
    from cs2stats import radar
    if not map_name.replace("_", "").isalnum():
        abort(400)
    png = radar.radar_png(map_name, request.args.get("layer", ""))
    if not png:
        abort(404)
    return send_from_directory(png.parent, png.name, max_age=86400)


# ---------- Binds: teclas y miras (cs2stats/binds.py, cs2stats/miras.py) y precios del juego (economia.py) ----------
def _my_steamid():
    return db.active_account() or db.get_setting("gsi_steamid")


@app.get("/api/binds")
def binds_state():
    from cs2stats import binds
    return jsonify(binds.state(_my_steamid()))


@app.post("/api/binds")
def binds_save():
    from cs2stats import binds
    body = request.get_json(silent=True) or {}
    return jsonify({"ok": True, "plan": binds.save_plan(body.get("binds"), body.get("notes"))})


@app.get("/api/economia")
def economia_catalog():
    from cs2stats import economia
    return jsonify(economia.catalog())


@app.get("/api/miras")
def miras_summary():
    from cs2stats import miras
    d = miras.summary([_my_steamid()])
    if d["status"]["pending"] and not d["status"]["running"]:
        miras.backfill_async()             # partidas importadas antes de guardar las miras: se leen ahora
        d["status"]["running"] = True
    return jsonify(d)


# ---------- Mapas: callouts (zonas con el nombre que usan los jugadores) ----------
@app.get("/api/callouts")
def callouts_list():
    from cs2stats import callouts
    n = {r["map"]: r["n"] for r in db.q("SELECT map, COUNT(*) n FROM matches WHERE status='finished' GROUP BY map")}
    return jsonify({"maps": [{**m, "matches": n.get(m["map"], 0)} for m in callouts.available()],
                    "lang": callouts.lang_pref()})


@app.get("/api/callouts/<map_name>")
def callouts_map(map_name):
    from cs2stats import callouts, radar
    d = callouts.info(map_name)
    if not d:
        abort(404)
    d["radar_layers"] = [l for l in d["layers"] if not l or radar.radar_png(map_name, l)]
    return jsonify(d)


@app.get("/api/callouts/<map_name>/stats")
def callouts_stats(map_name):
    from cs2stats import callouts
    if not callouts.load(map_name):
        abort(404)
    return jsonify(callouts.stats(map_name))


@app.get("/api/practica/<map_name>")
def practica_deaths(map_name):
    """Dónde te matan en ese mapa, juntado por sitio, con la línea de consola para practicarlo."""
    import re as _re
    from cs2stats import practica
    if not _re.fullmatch(r"\w+", map_name):
        abort(404)
    last = request.args.get("last", type=int)
    d = practica.deaths(map_name, [], last=last if last and last > 0 else None, mode=request.args.get("mode") or None)
    h = d["heights"]
    if h["pending"] and not h["running"]:
        practica.backfill_async()          # alturas de las demos que siguen en el disco (una vez cada una)
    return jsonify(d)


@app.delete("/api/match/<int:mid>")
def delete_match(mid):
    with db.transaction() as c:
        for t in ("match_players", "rounds", "weapon_kills", "match_spatial"):
            c.execute(f"DELETE FROM {t} WHERE match_id=?", (mid,))
        c.execute("DELETE FROM matches WHERE id=?", (mid,))
        # Se recuerda la demo como ignorada para no reimportarla sola
        c.execute("UPDATE imported_files SET status='ignored', match_id=NULL WHERE match_id=?", (mid,))
    return jsonify(ok=True)


@app.get("/api/live")
def live():
    return jsonify(gsi.live_status())


@app.get("/api/jugadores")
def jugadores():
    """Jugadores de la partida (la indicada o la última con demo) con su índice de sospecha."""
    from cs2stats import sospecha
    from cs2stats import rivales
    return jsonify(rivales.enrich(sospecha.roster(request.args.get("match", type=int), force=bool(request.args.get("force")))))


@app.get("/api/jugadores/ultima")
def jugadores_ultima():
    """Jugadores de tu partida más reciente: con demo, exactos; sin ella, según Steam y GSI."""
    from cs2stats import sospecha
    from cs2stats import rivales
    return jsonify(rivales.enrich(sospecha.latest(force=bool(request.args.get("force")), match_id=request.args.get("match", type=int))))


@app.get("/api/jugadores/partidas")
def jugadores_partidas():
    """Tus 10 últimas partidas jugadas, para elegir cuál revisar en la tarjeta Jugadores."""
    from cs2stats import sospecha
    return jsonify(sospecha.recent_matches(10))


@app.get("/api/baneos")
def baneos_get():
    """Rastreador de baneos: quién de tus partidas fue baneado después de jugar contigo."""
    from cs2stats import baneos
    return jsonify(baneos.summary())


@app.post("/api/baneos/comprobar")
def baneos_check():
    """Vuelve a comprobar ahora en Steam a todos los jugadores con los que has coincidido."""
    from cs2stats import baneos
    r = baneos.refresh()
    return jsonify({**r, "summary": baneos.summary()})


@app.post("/api/baneos/avisos")
def baneos_notify():
    from cs2stats import db as _db
    _db.set_setting("ban_notify", "1" if (request.get_json(silent=True) or {}).get("on") else "0")
    return jsonify(ok=True)


@app.get("/api/veto")
def veto_get():
    """Scouting del veto: FACEIT en curso (rivales antes del veto) y plan de Premier con tu grupo."""
    from cs2stats import scouting
    try:
        mates = json.loads(db.get_setting("veto_mates") or "[]")
    except ValueError:
        mates = []
    cands = scouting.mates_candidates()
    ok = {c["steamid"] for c in cands}
    mates = [m for m in mates if m in ok]
    return jsonify(faceit=scouting.faceit_live(force=bool(request.args.get("force"))),
                   premier=scouting.premier_plan(mates) if mates else None,
                   mates=cands, selected=mates, notify=db.get_setting("veto_notify", "1") == "1")


@app.post("/api/veto/grupo")
def veto_mates():
    d = request.get_json(silent=True) or {}
    db.set_setting("veto_mates", json.dumps([str(x) for x in d.get("steamids") or []][:4]))
    return jsonify(ok=True)


@app.post("/api/veto/avisos")
def veto_notify():
    db.set_setting("veto_notify", "1" if (request.get_json(silent=True) or {}).get("on") else "0")
    return jsonify(ok=True)


@app.get("/api/jugadores/vivo")
def jugadores_vivo():
    """Jugadores de la partida en curso según Steam («jugadores recientes»), con su índice de sospecha."""
    from cs2stats import sospecha
    mid = request.args.get("match", type=int)
    if not mid:
        return jsonify(players=[], error="Falta la partida")
    from cs2stats import rivales
    return jsonify(rivales.enrich(sospecha.live_roster(mid, force=bool(request.args.get("force")))))


def _aviso_jugadas():
    from cs2stats import clipextras
    try:
        return clipextras.pending()
    except Exception:
        return None


@app.get("/api/clips/opciones")
def clips_opciones():
    from cs2stats import clipextras, clipenc
    return jsonify({**clipextras.settings(), "ffmpeg": bool(clipenc.ffmpeg_path())})


@app.post("/api/clips/opciones")
def clips_opciones_set():
    from cs2stats import clipextras
    return jsonify(clipextras.save_settings(request.get_json(silent=True) or {}))


@app.post("/api/clips/musica/elegir")
def clips_musica_elegir():
    from cs2stats import clipextras
    r = clipextras.choose_music()
    return jsonify(r or {**clipextras.settings(), "cancelled": True})


@app.post("/api/clips/musica/aplicar")
def clips_musica_aplicar():
    """Clips 2D: la música se mezcla en el vídeo ya guardado (solo en archivos que creó la app)."""
    from cs2stats import clipextras, saves
    p = (request.get_json(silent=True) or {}).get("path") or ""
    if not p or not saves.allowed(Path(p)):
        abort(400)
    return jsonify(ok=clipextras.add_music(p))


@app.post("/api/clips/aviso/visto")
def clips_aviso_visto():
    from cs2stats import clipextras
    clipextras.dismiss()
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    if request.args.get("redetect"):
        config.redetect()
    det = config.cs2_detection()
    d = config.cs2_game_dir()
    cfg = d / "cfg" / config.GSI_CFG_NAME if d else None
    ex = importer.excluded_ids()
    active = importer.ensure_active()
    counts = importer.match_counts()
    return jsonify({
        "active_account": active,
        "logros_nuevos": logros.new_count(),
        "aviso_jugadas": _aviso_jugadas(),
        "xp": xp.brief(),
        "account_matches": {k: counts.get(k, 0) for k in importer.accounts()},
        "account_info": importer.account_info() if request.args.get("cuentas") else None,
        "cs2_dir": str(d) if d else None,
        "cs2_how": det["how"],
        "upload_dir": str(config.UPLOAD_DIR),
        "excluded": {i: n for i, n in {**importer.found_accounts(), **config.local_steam_accounts()}.items() if i in ex},
        "gsi_installed": bool(cfg and cfg.exists()),
        "gsi_last": gsi.live["last"],
        "accounts": importer.accounts(),
        "my_ids": importer.my_ids(),
        "demo_folders": [str(f) for f in config.demo_folders()],
        "scanner": importer.status,
        "pending": len(importer.pending_demos()),
        "errors": db.q("SELECT path, message, at FROM imported_files WHERE status='error' ORDER BY at DESC"),
    })


@app.post("/api/accounts/exclude")
def accounts_exclude():
    """Quitar una cuenta de la app (sus partidas nuevas se ignoran) o volver a añadirla."""
    b = request.get_json(silent=True) or {}
    sid, on = str(b.get("id") or ""), bool(b.get("exclude"))
    if not sid.isdigit():
        abort(400)
    ex = importer.excluded_ids()
    if on:
        if sid in importer.accounts() and len(importer.accounts()) <= 1:
            return jsonify(ok=False, message="Tiene que quedar al menos una cuenta"), 400
        ex.add(sid)
    else:
        ex.discard(sid)
    db.set_setting("excluded_steamids", ",".join(sorted(ex)))
    importer.ensure_active()   # si quitas la cuenta que estabas viendo, pasa a otra
    return jsonify(ok=True)


@app.post("/api/accounts/active")
def accounts_active():
    """Elegir qué cuenta se ve en la app: sus estadísticas van por separado de las demás."""
    sid = str((request.get_json(silent=True) or {}).get("id") or "")
    if sid not in importer.accounts():
        return jsonify(ok=False, message="Esa cuenta no está en la app"), 400
    db.set_setting(db.ACTIVE_KEY, sid)
    return jsonify(ok=True, active=sid)


@app.post("/api/accounts/search")
def accounts_search():
    """«Buscar más cuentas»: revisa todos los Steam del PC (también carpetas userdata) y, si se pasa
    un SteamID64 o un enlace de perfil, añade esa cuenta a mano."""
    b = request.get_json(silent=True) or {}
    found = importer.found_accounts()
    before = set(importer.accounts())
    manual = str(b.get("manual") or "").strip()
    if manual:
        try:
            sid, name = _resolve_steam_profile(manual)
        except ValueError as e:
            return jsonify(ok=False, message=str(e)), 400
        found[sid] = name
    try:
        for sid, name in config.search_steam_accounts().items():
            found.setdefault(sid, name)
    except OSError as e:
        print("[cuentas]", e)
    importer.save_found_accounts(found)
    ex = importer.excluded_ids()
    if manual and sid in ex:   # añadirla a mano es volver a quererla en la app
        ex.discard(sid)
        db.set_setting("excluded_steamids", ",".join(sorted(ex)))
    new = {k: v for k, v in importer.accounts().items() if k not in before}
    hidden = {k: v for k, v in found.items() if k in importer.excluded_ids()}
    if new:
        msg = "Cuentas nuevas: " + ", ".join(new.values())
    elif hidden:
        msg = "No hay cuentas nuevas. Quitaste de la app: " + ", ".join(hidden.values()) + " (puedes volver a añadirla en Configuración → Mi cuenta)"
    else:
        msg = "No he encontrado más cuentas en este PC. Puedes añadir una a mano con su enlace de perfil de Steam."
    return jsonify(ok=True, new=new, message=msg)


def _resolve_steam_profile(text):
    """SteamID64, steamcommunity.com/profiles/<id> o steamcommunity.com/id/<nombre> -> (steamid64, nombre)."""
    import re
    import urllib.parse
    import urllib.request
    m = re.search(r"(7656\d{13})", text)
    vanity = None if m else re.search(r"steamcommunity\.com/id/([A-Za-z0-9_-]+)", text)
    if not m and not vanity:
        if re.fullmatch(r"[A-Za-z0-9_-]{2,32}", text):
            vanity = re.match(r"(.*)", text)
        else:
            raise ValueError("Pega tu SteamID64 (7656…) o el enlace de tu perfil de Steam")
    url = (f"https://steamcommunity.com/profiles/{m.group(1)}?xml=1" if m else
           f"https://steamcommunity.com/id/{urllib.parse.quote(vanity.group(1))}?xml=1")
    name = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (cs2stats-local)"})
        xml = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "ignore")
        sid = re.search(r"<steamID64>(\d+)</steamID64>", xml)
        nm = re.search(r"<steamID><!\[CDATA\[(.*?)\]\]></steamID>", xml, re.S)
        name = nm.group(1).strip() if nm else None
        if sid:
            return sid.group(1), name or sid.group(1)
    except OSError:
        pass
    if m:
        return m.group(1), m.group(1)
    raise ValueError("No he encontrado ese perfil de Steam (o no hay conexión)")


@app.post("/api/scan")
def scan():
    threading.Thread(target=importer.scan_now, daemon=True).start()
    return jsonify(ok=True)


@app.post("/api/retry")
def retry():
    importer.retry_errors()
    threading.Thread(target=importer.scan_now, daemon=True).start()
    return jsonify(ok=True)


@app.post("/api/install-gsi")
def install_gsi():
    ok, msg = config.install_gsi_cfg()
    return jsonify(ok=ok, message=msg)


@app.post("/api/import")
def upload():
    f = request.files.get("demo")
    if not f or not f.filename.lower().endswith(".dem"):
        return jsonify(ok=False, message="Sube un archivo .dem"), 400
    dest = config.UPLOAD_DIR / secure_filename(f.filename)
    f.save(dest)
    return jsonify(importer.import_demo(dest))


@app.post("/api/import-csstats")
def upload_csstats():
    f = request.files.get("page")
    if not f or not f.filename.lower().endswith((".html", ".htm")):
        return jsonify(ok=False, message="Sube la página de csstats guardada (.html)"), 400
    dest = config.CSSTATS_DIR / secure_filename(f.filename)
    f.save(dest)
    try:
        r = importer.import_csstats_file(dest)
    except Exception as e:
        return jsonify(ok=False, message=str(e)), 400
    return jsonify(r)


@app.get("/api/autodemo")
def autodemo_status():
    from cs2stats import autodemo
    key = db.get_setting("steam_webapi_key") or ""
    return jsonify({
        "status": autodemo.status,
        "enabled": db.get_setting("autodemo_enabled", "1") == "1",
        "webapi": {"key": ("•" * 8 + key[-4:]) if key else None,
                   "auth": bool(db.get_setting("steam_auth_code")),
                   "last_code": db.get_setting("steam_last_sharecode"),
                   "status": db.get_setting("webapi_status")},
        "recent": db.q("SELECT * FROM auto_demos ORDER BY matchtime DESC LIMIT 15"),
    })


@app.post("/api/autodemo/run")
def autodemo_run():
    from cs2stats import autodemo
    threading.Thread(target=autodemo.run_once, kwargs={"force": True}, daemon=True).start()
    return jsonify(ok=True)


@app.post("/api/autodemo/settings")
def autodemo_settings():
    import re as _re
    from cs2stats import webapi
    d = request.get_json(silent=True) or {}
    if "enabled" in d:
        db.set_setting("autodemo_enabled", "1" if d["enabled"] else "0")
    key, auth, code = (str(d.get(k) or "").strip() for k in ("key", "auth", "last_code"))
    if key:
        if not _re.fullmatch(r"[0-9A-Fa-f]{32}", key):
            return jsonify(ok=False, message="La clave de la Web API son 32 caracteres (0-9, A-F)"), 400
        db.set_setting("steam_webapi_key", key.upper())
    if auth:
        if not _re.fullmatch(r"[A-Za-z0-9]{4}-[A-Za-z0-9]{5}-[A-Za-z0-9]{4}", auth):
            return jsonify(ok=False, message="El código de autenticación tiene el formato XXXX-XXXXX-XXXX"), 400
        db.set_setting("steam_auth_code", auth.upper())
    if code:
        if not webapi.valid_sharecode(code):
            return jsonify(ok=False, message="El código de partida empieza por CSGO- (p. ej. CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx)"), 400
        db.set_setting("steam_last_sharecode", code)
    if d.get("clear_webapi"):
        for k in ("steam_webapi_key", "steam_auth_code", "steam_last_sharecode", "webapi_status"):
            db.ex("DELETE FROM settings WHERE key=?", (k,))
    return jsonify(ok=True, message="Guardado")


@app.get("/api/leetify/key")
def leetify_key_get():
    from cs2stats import leetify
    return jsonify(key=leetify.masked(), status=db.get_setting("leetify_status"))


@app.post("/api/leetify/key")
def leetify_key_set():
    """Guarda la clave de la API de Leetify (comprobándola antes). Con «clear», la borra."""
    from cs2stats import leetify
    d = request.get_json(silent=True) or {}
    if d.get("clear"):
        db.ex("DELETE FROM settings WHERE key IN ('leetify_api_key', 'leetify_status')")
        return jsonify(ok=True, message="Clave borrada")
    k = str(d.get("key") or "").strip()
    if not k:
        return jsonify(ok=False, message="Pega la clave de Leetify"), 400
    ok, msg = leetify.validate(k)
    if not ok:
        return jsonify(ok=False, message=msg), 400
    db.set_setting("leetify_api_key", k)
    db.set_setting("leetify_status", "Clave válida")
    # Las comprobaciones hechas sin clave se repiten ya (si no, esperarían 12 h)
    try:
        db.ex("DELETE FROM player_checks WHERE data LIKE '%\"full\": false%'")
    except Exception:
        pass
    return jsonify(ok=True, message="Clave válida y guardada")


@app.get("/api/inventory")
def inventory_get():
    from cs2stats import inventory
    return jsonify(inventory.latest())


@app.post("/api/inventory/refresh")
def inventory_refresh():
    from cs2stats import inventory
    threading.Thread(target=inventory.refresh, daemon=True).start()
    return jsonify(ok=True)


# Clips con la tarjeta gráfica (NVENC por ffmpeg): la página manda los fotogramas RGBA por un WebSocket local
# (cs2stats/clipenc.py) y aquí se ponen en marcha, se cierran y se sirven los vídeos
@app.get("/api/clip-enc/caps")
def clip_enc_caps():
    from cs2stats import clipenc
    return jsonify(dict(clipenc.caps(refresh=request.args.get("refresh") == "1"),
                        desktop_ws=clipenc.desktop_encoder(), dir=str(clipenc.clips_dir())))


# Carpeta de los clips: los vídeos se guardan ahí directamente (no se descargan)
@app.get("/api/clips/dir")
def clips_dir_get():
    from cs2stats import clipenc
    return jsonify(dir=str(clipenc.clips_dir()), default=str(clipenc.default_dir()))


@app.post("/api/clips/dir/choose")
def clips_dir_choose():
    from cs2stats import clipenc
    import subprocess
    try:
        d = clipenc.choose_dir()
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify(ok=False, message=f"No se pudo abrir el selector: {e}"), 500
    return jsonify(ok=bool(d), dir=str(d or clipenc.clips_dir()))


@app.post("/api/clips/dir/reset")
def clips_dir_reset():
    from cs2stats import clipenc
    return jsonify(ok=True, dir=str(clipenc.set_clips_dir(None)))


@app.post("/api/clips/reveal")
def clips_reveal():
    from cs2stats import clipenc
    clipenc.reveal((request.get_json(silent=True) or {}).get("name"))
    return jsonify(ok=True)


@app.get("/api/clips/file")
def clips_file():
    from flask import send_file
    from cs2stats import clipenc
    p = clipenc.clip_file(request.args.get("name", ""))
    if not p:
        abort(404)
    return send_file(p, mimetype={".webm": "video/webm", ".mkv": "video/x-matroska"}.get(p.suffix.lower(), "video/mp4"), conditional=True, max_age=0)


@app.post("/api/clips/save")
def clips_save():
    from cs2stats import clipenc
    try:
        return jsonify(clipenc.save_upload(request.args.get("name"), request.stream, request.content_length or 0))
    except OSError as e:
        return jsonify(ok=False, message=str(e)), 500


# Dónde se guarda cada cosa (clips 2D, clips 3D, tarjetas PNG) y el «Guardar como» de Windows (cs2stats/saves.py)
@app.get("/api/saves")
def saves_get():
    from cs2stats import saves
    return jsonify(saves.info())


@app.post("/api/saves/ask")
def saves_set_ask():
    from cs2stats import saves
    saves.set_ask(bool((request.get_json(silent=True) or {}).get("on")))
    return jsonify(saves.info())


def _kind():
    from cs2stats import saves
    k = request.args.get("kind") or (request.get_json(silent=True) or {}).get("kind")
    if k not in saves.KINDS:
        abort(400)
    return k


@app.post("/api/saves/folder/choose")
def saves_folder_choose():
    from cs2stats import saves
    import subprocess
    k = _kind()
    try:
        d = saves.choose_folder(k)
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify(ok=False, message=f"No se pudo abrir el selector: {e}"), 500
    return jsonify(ok=bool(d), dir=str(d or saves.folder(k)), info=saves.info())


@app.post("/api/saves/folder/reset")
def saves_folder_reset():
    from cs2stats import saves
    k = _kind()
    return jsonify(ok=True, dir=str(saves.set_folder(k, None)), info=saves.info())


@app.post("/api/saves/folder/open")
def saves_folder_open():
    from cs2stats import saves
    saves.open_folder(_kind())
    return jsonify(ok=True)


@app.post("/api/saves/save-as")
def saves_save_as():
    """Antes de crear un vídeo: «Guardar como» de Windows (si está activado). {ask: false} si no hay que
    preguntar; {cancelled: true} si cerraste el cuadro."""
    from cs2stats import saves
    import subprocess
    k, b = _kind(), request.get_json(silent=True) or {}
    try:
        if saves.first_time(k):   # primera vez: se elige la carpeta y el vídeo va ahí, sin más cuadros
            d = saves.choose_folder(k, first=True)
            return jsonify(ask=True, cancelled=True) if d is None else jsonify(ask=False, dir=str(d))
        if not saves.ask_enabled():
            return jsonify(ask=False)
        p = saves.save_as(k, b.get("name"))
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify(ok=False, message=f"No se pudo abrir la ventana de Windows: {e}"), 500
    return jsonify(ask=True, cancelled=p is None, path=str(p) if p else None)


@app.post("/api/saves/place")
def saves_place():
    """Tras crear un vídeo 2D: lo mueve de su carpeta a la ruta elegida en «Guardar como»."""
    from cs2stats import saves
    b = request.get_json(silent=True) or {}
    try:
        p = saves.place(_kind(), b.get("src") or "", b.get("dest"))
    except (ValueError, OSError) as e:
        return jsonify(ok=False, message=str(e)), 400
    return jsonify(ok=True, path=str(p), name=p.name, size=p.stat().st_size)


@app.post("/api/saves/png")
def saves_png():
    """Tarjeta PNG hecha en la página: «Guardar como» (si está activado) o directa a su carpeta."""
    from cs2stats import saves
    import subprocess
    data = request.get_data(cache=False)
    if not data.startswith(b"\x89PNG") or len(data) > 40 << 20:
        return jsonify(ok=False, message="No es una imagen PNG"), 400
    name = request.args.get("name") or "cs2.png"
    try:
        first = saves.first_time("png")
        if first and saves.choose_folder("png", first=True) is None:
            return jsonify(ok=False, cancelled=True)
        if saves.ask_enabled() and not first:
            p = saves.save_as("png", name)
            if p is None:
                return jsonify(ok=False, cancelled=True)
        else:
            d = saves.folder("png")
            d.mkdir(parents=True, exist_ok=True)
            p = saves.unique_path(d, name, (".png",))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        saves.remember(p)
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify(ok=False, message=str(e)), 500
    return jsonify(ok=True, path=str(p), name=p.name)


@app.get("/api/saves/file")
def saves_file():
    from flask import send_file
    from cs2stats import saves
    p = request.args.get("path", "")
    if not saves.allowed(p) or Path(p).suffix.lower() in saves.EXPORT_EXT:
        abort(404)
    ext = Path(p).suffix.lower()
    return send_file(p, mimetype={".webm": "video/webm", ".mkv": "video/x-matroska", ".png": "image/png"}.get(ext, "video/mp4"),
                     conditional=True, max_age=0)


@app.get("/api/exportar")
def exportar_info():
    """Cuántas filas tiene cada cosa, con y sin los filtros de arriba (Configuración → Exportar datos)."""
    from cs2stats import exportar, saves
    where, args = _where()
    return jsonify(all=exportar.counts(), filtered=exportar.counts(where, args), sets=exportar.SETS,
                   labels=exportar.SET_LABEL, dir=str(saves.folder("exports")), custom=not saves.first_time("exports"))


@app.post("/api/exportar")
def exportar_hacer():
    """Crea el Excel / CSV / JSON y lo guarda en la carpeta de exportaciones (o donde digas en «Guardar como»)."""
    from cs2stats import exportar, saves
    import subprocess
    b = request.get_json(silent=True) or {}
    where, args = _where() if b.get("filtered") else ("status='finished'", ())
    try:
        data, name = exportar.build(b.get("fmt") or "xlsx", b.get("sets") or [], where, args)
        first = saves.first_time("exports")
        if first and saves.choose_folder("exports", first=True) is None:
            return jsonify(ok=False, cancelled=True)
        if saves.ask_enabled() and not first:
            p = saves.save_as("exports", name)
            if p is None:
                return jsonify(ok=False, cancelled=True)
        else:
            d = saves.folder("exports")
            d.mkdir(parents=True, exist_ok=True)
            p = saves.unique_path(d, name, saves.EXPORT_EXT)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        saves.remember(p)
    except (OSError, subprocess.SubprocessError) as e:
        return jsonify(ok=False, message=str(e)), 500
    return jsonify(ok=True, path=str(p), name=p.name, size=len(data))


@app.post("/api/saves/reveal")
def saves_reveal():
    from cs2stats import saves
    saves.reveal((request.get_json(silent=True) or {}).get("path"))
    return jsonify(ok=True)


# Clips 3D: CS2 reproduce la demo (modo herramientas, VConsole) y OBS graba
@app.get("/api/clip3d/check")
def clip3d_check():
    from cs2stats import clip3d
    return jsonify(clip3d.check())


@app.get("/api/clip3d/status")
def clip3d_status():
    from cs2stats import clip3d
    return jsonify(clip3d.status() or {})


@app.post("/api/clip3d/start")
def clip3d_start():
    from cs2stats import clip3d
    b = request.get_json(silent=True) or {}
    try:
        # «cuts»: los tramos importantes de la jugada (opción «Con cortes»); sin ellos, se graba entera
        items = [{"match_id": int(x["match_id"]), "round": int(x.get("round") or 0),
                  "t0": int(x["t0"]), "t1": int(x["t1"]),
                  "cuts": [[int(c0), int(c1)] for c0, c1 in (x.get("cuts") or [])[:20] if int(c1) > int(c0)] or None,
                  "title": str(x.get("title") or "")[:24], "sub": str(x.get("sub") or "")[:90]} for x in b.get("items") or []]
        return jsonify(clip3d.start(items, b.get("name") or "cs2-3d", {"hud": b.get("hud"), "q": str(b.get("q") or "1080"),
                                                                     "fps": str(b.get("fps") or "60"), "pre": 1,
                                                                     "fmt": "9:16" if b.get("fmt") == "9:16" else "16:9",
                                                                     "dest": b.get("dest") or None}))
    except (KeyError, TypeError, ValueError) as e:
        return jsonify(ok=False, message=f"Datos no válidos: {e}"), 400
    except RuntimeError as e:
        return jsonify(ok=False, message=str(e)), 409


@app.post("/api/clip3d/cancel")
def clip3d_cancel():
    from cs2stats import clip3d
    return jsonify(clip3d.cancel() or {})


@app.post("/api/clip-enc/start")
def clip_enc_start():
    from cs2stats import clipenc
    try:
        return jsonify(clipenc.start(request.get_json(silent=True) or {}))
    except (ValueError, RuntimeError, OSError) as e:
        return jsonify(ok=False, message=str(e)), 400


@app.post("/api/clip-enc/<job_id>/finish")
def clip_enc_finish(job_id):
    from cs2stats import clipenc
    try:
        return jsonify(clipenc.finish(job_id))
    except KeyError:
        abort(404)
    except (RuntimeError, OSError) as e:
        return jsonify(ok=False, message=str(e)), 500


@app.post("/api/clip-enc/<job_id>/cancel")
def clip_enc_cancel(job_id):
    from cs2stats import clipenc
    clipenc.cancel(job_id)
    return jsonify(ok=True)


# Opciones de la interfaz (claves «cs2fp.*» del localStorage: apariencia, clips, replay…). Se guardan
# también aquí para que valgan igual en Chrome y en la app de escritorio (WebView2 tiene su propio almacén).
UI_PREFIX, UI_MAX = "cs2fp.", 100_000
_ui_lock = threading.Lock()


def _ui_prefs():
    try:
        d = json.loads(db.get_setting("ui_prefs") or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


@app.get("/api/ui-prefs")
def ui_prefs_get():
    return jsonify(_ui_prefs())


@app.post("/api/ui-prefs")
def ui_prefs_set():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify(ok=False, message="Formato no válido"), 400
    with _ui_lock:
        prefs = _ui_prefs()
        for k, v in d.items():
            if not (isinstance(k, str) and k.startswith(UI_PREFIX) and len(k) <= 64):
                continue
            if v is None:
                prefs.pop(k, None)
            elif isinstance(v, str) and len(v) <= UI_MAX:
                prefs[k] = v
        db.set_setting("ui_prefs", json.dumps(prefs, ensure_ascii=False))
    return jsonify(ok=True)


# ---------- Apariencia: imagen de fondo propia y nombres para el modo streamer ----------
_BG_TYPES = {b"\xff\xd8\xff": ("jpg", "image/jpeg"), b"\x89PNG": ("png", "image/png"), b"RIFF": ("webp", "image/webp"), b"GIF8": ("gif", "image/gif")}


def _ui_bg_file():
    for ext in ("jpg", "png", "webp", "gif"):
        f = config.DATA_DIR / f"ui-fondo.{ext}"
        if f.exists():
            return f
    return None


@app.get("/api/ui-bg")
def ui_bg_get():
    f = _ui_bg_file()
    if not f:
        abort(404)
    r = send_from_directory(f.parent, f.name, max_age=0)
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.post("/api/ui-bg")
def ui_bg_set():
    up = request.files.get("file")
    data = up.read(12 * 1024 * 1024 + 1) if up else b""
    if not data:
        return jsonify(ok=False, message="No llegó ninguna imagen"), 400
    if len(data) > 12 * 1024 * 1024:
        return jsonify(ok=False, message="La imagen pasa de 12 MB"), 400
    kind = next((v for k, v in _BG_TYPES.items() if data.startswith(k)), None)
    if not kind or (kind[0] == "webp" and data[8:12] != b"WEBP"):
        return jsonify(ok=False, message="Usa una imagen JPG, PNG, WEBP o GIF"), 400
    old = _ui_bg_file()
    if old:
        old.unlink(missing_ok=True)
    (config.DATA_DIR / f"ui-fondo.{kind[0]}").write_bytes(data)
    return jsonify(ok=True, v=str(int(time.time())))


@app.delete("/api/ui-bg")
def ui_bg_del():
    f = _ui_bg_file()
    if f:
        f.unlink(missing_ok=True)
    return jsonify(ok=True)


@app.get("/api/streamer-names")
def streamer_names():
    """Nombres de los demás jugadores de tus partidas (para cambiarlos por alias) y los tuyos (que se quedan)."""
    mine = set(importer.my_ids())
    rows = db.q_all("SELECT steamid, name FROM match_players WHERE name IS NOT NULL AND name != '' GROUP BY steamid, name")
    me = sorted({r["name"] for r in rows if r["steamid"] in mine})
    others = sorted({r["name"] for r in rows if r["steamid"] not in mine and len(r["name"].strip()) >= 2} - set(me), key=len, reverse=True)
    return jsonify(me=me, others=others[:6000])


@app.get("/api/csstats-profile")
def csstats_profile():
    raw = db.get_setting(_acc_key("csstats_profile"))
    return jsonify(json.loads(raw) if raw else None)


# ---------- Lineups (de demos de profesionales en demos\pro) ----------
@app.get("/api/lineups")
def lineups_summary():
    from cs2stats import lineups
    return jsonify(lineups.summary())


@app.get("/api/lineups/map/<map_name>")
def lineups_map(map_name):
    from cs2stats import lineups
    if not map_name.replace("_", "").isalnum():
        abort(400)
    return jsonify(lineups.lineups(map_name))


@app.post("/api/lineups/scan")
def lineups_scan():
    from cs2stats import lineups
    threading.Thread(target=lineups.run_once, daemon=True, name="lineups-scan").start()
    return jsonify(ok=True)


@app.post("/api/lineups/fav")
def lineups_fav():
    from cs2stats import lineups
    b = request.get_json(silent=True) or {}
    if not b.get("key"):
        abort(400)
    lineups.set_fav(str(b["key"]), bool(b.get("on")))
    return jsonify(ok=True)


@app.post("/api/lineups/forget")
def lineups_forget():
    from cs2stats import lineups
    lineups.forget(str((request.get_json(silent=True) or {}).get("path", "")))
    return jsonify(ok=True)


@app.post("/api/lineups/shots")
def lineups_shots_start():
    """Capturas en CS2: las que faltan o se han quedado desfasadas de un mapa ({map}), de todos los mapas
    ({all: true}), o solo una ({map, key}) aunque ya exista."""
    from cs2stats import lineshots, lineups
    b = request.get_json(silent=True) or {}
    if b.get("all"):
        maps = [m["map"] for m in lineups.summary()["maps"]]
    else:
        maps = [str(b.get("map") or "")]
        if not maps[0].replace("_", "").isalnum():
            abort(400)
    items = []
    for mp in maps:
        ls = lineups.lineups(mp).get("lineups", [])
        if b.get("key"):
            ls = [l for l in ls if l["key"] == b["key"]]
        else:
            ls = [l for l in ls if not l.get("shot") or l.get("shot_old")]
        items += [{"map": mp, "key": l["key"], "pos": l["pos"], "crouch": l["crouch"]} for l in ls]
    try:
        return jsonify(lineshots.start(items))
    except RuntimeError as e:
        return jsonify(error=str(e)), 409


@app.get("/api/update")
def update_status():
    from cs2stats import updater
    return jsonify(updater.status())


@app.post("/api/update/check")
def update_check():
    from cs2stats import updater
    return jsonify(updater.check())


@app.post("/api/update/install")
def update_install():
    from cs2stats import updater
    try:
        return jsonify(updater.start_install())
    except RuntimeError as e:
        return jsonify(error=str(e)), 409


@app.get("/api/lineups/shots/status")
def lineups_shots_status():
    from cs2stats import lineshots
    return jsonify(lineshots.status())


@app.post("/api/lineups/shots/cancel")
def lineups_shots_cancel():
    from cs2stats import lineshots
    return jsonify(lineshots.cancel())


@app.get("/api/lineups/shot/<map_name>/<sid>/<kind>")
def lineups_shot(map_name, sid, kind):
    from cs2stats import lineshots
    if not map_name.replace("_", "").isalnum() or not sid.isalnum() or kind not in ("zoom", "wide"):
        abort(400)
    p = lineshots.find_shot(map_name, sid, kind)
    if not p:
        abort(404)
    return send_from_directory(p.parent, p.name, max_age=0,
                               mimetype="image/webp" if p.suffix == ".webp" else "image/jpeg")


@app.post("/api/lineups/open")
def lineups_open():
    """Abre la carpeta demos\\pro o una página fija (HLTV, csnades) en Chrome."""
    from cs2stats import lineups
    from cs2stats.browser import open_url
    b = request.get_json(silent=True) or {}
    what = b.get("what")
    if what == "folder":
        os.startfile(lineups.PRO_DIR)
    elif what == "hltv":
        open_url("https://www.hltv.org/results?stars=1")
    elif what == "csnades":
        mp = str(b.get("map") or "").removeprefix("de_")
        kind = {"smoke": "smokes", "flash": "flashbangs", "molotov": "molotovs"}.get(b.get("kind"), "")
        open_url("https://csnades.gg/" + (f"{mp}/{kind}" if mp.isalnum() and kind else mp if mp.isalnum() else ""))
    else:
        abort(400)
    return jsonify(ok=True)


# ---------- Retos semanales y Tu mes en CS2 (Extras) ----------
@app.get("/api/retos")
def retos_panel():
    from cs2stats import retos
    return jsonify(retos.panel())


@app.get("/api/mes")
def mes_panel():
    from cs2stats import mes
    m = request.args.get("m")
    if m and not (len(m) == 7 and m[4] == "-" and m.replace("-", "").isdigit()):
        return jsonify({"error": "Mes no válido"}), 400
    return jsonify(mes.summary(m))


# ---------- Vista para OBS (fuente de navegador) ----------
@app.get("/overlay")
def overlay_page():
    return send_from_directory(Path(app.root_path) / "static", "overlay.html", max_age=0)


_overlay_aim = {"t": 0, "v": None}
AIM_AXES = ("first_acc", "xhair", "ttd", "hs_hits")   # Puntería, Mira, Rapidez y Cabeza del hexágono de «Tu nivel»


def _overlay_career():
    """Tus números de siempre (los mismos del resumen de Estadísticas) y la nota de aim (0–100)."""
    k = _kpis(_agg("status='finished'", []))
    out = {"kd": k["kd"], "rating": k["rating"], "adr": k["adr"], "aim": None}
    # Aim: media de tus percentiles de puntería frente a los demás jugadores de tus demos.
    # Es un cálculo grande (lee todas las demos): se guarda 10 minutos
    if time.time() - _overlay_aim["t"] > 600:
        _overlay_aim["t"] = time.time()
        try:
            from cs2stats import nivel
            hx = {h["key"]: h["me"] for h in nivel.level()["hexagon"]}
            vals = [hx[a] for a in AIM_AXES if hx.get(a) is not None]
            _overlay_aim["v"] = round(sum(vals) / len(vals)) if vals else None
        except Exception:
            _overlay_aim["v"] = None
    out["aim"] = _overlay_aim["v"]
    return out


@app.get("/api/overlay")
def overlay_data():
    """Lo justo para la vista de OBS: partida en vivo, tus números, Premier, FACEIT, nivel y la sesión de hoy."""
    live = gsi.live_status()
    m = live.get("match") if live.get("in_match") else None
    st = ((live.get("player") or {}).get("state") or {}) if m else {}
    out = {"in_match": bool(m), "phase": live.get("map_phase")}
    if m:
        r = (m["my_score"] or 0) + (m["enemy_score"] or 0)
        out["match"] = {"map": m["map"], "mode": m["mode"], "my_score": m["my_score"] or 0, "enemy_score": m["enemy_score"] or 0,
                        "round": r + 1, "kills": m["kills"] or 0, "deaths": m["deaths"] or 0, "assists": m["assists"] or 0,
                        "mvps": m["mvps"] or 0, "hs": round(100 * m["hs_kills"] / m["kills"]) if m["hs_kills"] is not None and m["kills"] else None,
                        "adr": round(m["damage"] / r) if m["damage"] is not None and r else None,
                        "side": (live.get("player") or {}).get("team")}
        out["state"] = {k: st.get(k) for k in ("health", "armor", "money", "round_kills")}
    pr = db.q1("SELECT premier_new FROM matches WHERE premier_new IS NOT NULL ORDER BY played_at DESC LIMIT 1")
    out["premier"] = pr["premier_new"] if pr else None
    try:
        out["career"] = _overlay_career()
    except Exception:
        out["career"] = None
    fp = faceit.cached_profile()
    out["faceit"] = {"level": fp.get("level"), "elo": fp.get("elo")} if fp and not fp.get("missing") and fp.get("level") else None
    try:
        out["xp"] = xp.brief()
    except Exception:
        out["xp"] = None
    day = datetime.now().strftime("%Y-%m-%d")
    today = db.q("""SELECT result, premier_old, premier_new FROM matches WHERE status='finished' AND substr(played_at, 1, 10)=?
                    AND COALESCE(mode,'') NOT IN ('custom')""", (day,))
    out["today"] = {"matches": len(today), "wins": sum(t["result"] == "W" for t in today),
                    "losses": sum(t["result"] == "L" for t in today),
                    "premier": sum(t["premier_new"] - t["premier_old"] for t in today if t["premier_new"] and t["premier_old"])}
    return jsonify(out)


@app.get("/")
def index():
    if remote.is_remote(request.environ):   # en el móvil, la página sabe que puede guardar lo visto (static/sw.js)
        html = (Path(app.root_path) / "static" / "index.html").read_text(encoding="utf-8")
        return make_response(html.replace('<html lang="es">', '<html lang="es" data-movil="1">', 1))
    return send_from_directory(Path(app.root_path) / "static", "index.html", max_age=0)


@app.after_request
def no_stale_assets(resp):
    # Que el navegador revise siempre la página y su JS/CSS: así los cambios se ven al recargar
    if request.path == "/" or request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


if __name__ == "__main__":
    if config.PORT == 3030:  # una copia de pruebas en otro puerto no toca el .cfg de CS2
        ok, msg = config.install_gsi_cfg()
        print("[GSI]", msg)
    importer.migrate_per_account()
    importer.ensure_active()
    importer.start_background(interval=600)  # busca demos nuevas en las carpetas cada 10 minutos
    if config.PORT == 3030:  # la copia de pruebas no descarga ni actualiza sola
        from cs2stats import autodemo, inventory
        autodemo.start_background(interval=600)
        inventory.start_background(every_hours=6)
        from cs2stats import news
        news.start_background(every_hours=6)  # noticias (traducidas), versión y market cap
        from cs2stats import utils_extra
        utils_extra.start_background()        # alertas de precio (cada hora) y copia semanal de la base de datos
        faceit.start_background()             # partidas y perfil de FACEIT cada 15 min (si hay clave)
        from cs2stats import lineups
        lineups.start_background()            # demos de profesionales en demos\pro (cada 30 s)
        from cs2stats import baneos
        baneos.start_background()             # baneos de los jugadores de tus partidas: nuevos cada 20 min, todos cada 6 h
        from cs2stats import scouting
        scouting.start_background()           # con CS2 abierto, mira cada 20 s si hay sala de FACEIT (aviso del veto)
        from cs2stats import jugadas
        jugadas.warm_async()                  # índice del Buscador de jugadas (solo las partidas nuevas tardan)
        from cs2stats import updater
        updater.start_background()            # busca versión nueva al arrancar y cada 6 h (solo avisa)
        try:  # arranque con CS2: si está activado y el vigilante no corre, se pone en marcha
            from cs2stats import autostart
            if autostart.status()["enabled"] and not autostart.watcher_running():
                autostart.enable()
        except Exception as e:
            print("[vigilante]", e)

    logros.warm_async()                       # resume las repeticiones para la pestaña Logros
    from cs2stats import economia, miras
    economia.warm_async()                     # precios de tu CS2 para el ayudante de economía y los binds de compra
    miras.backfill_async(delay=120)           # miras de las partidas importadas antes (si su demo sigue en el disco)
    from cs2stats import discord_rpc
    discord_rpc.start()                       # estado en Discord (solo hace algo si lo activas en Configuración → Discord)
    from cs2stats import practica
    practica.backfill_async(delay=180)        # alturas de cada mapa para «Practicar dónde te matan»
    if remote.enabled():
        remote.start(app)                     # ver la app desde el móvil (Configuración → Ver en el móvil)
    url = f"http://{config.HOST}:{config.PORT}"
    print(f"\n  CS2 Stats en {url}\n  (Ctrl+C para cerrar)\n")
    if not os.environ.get("CS2STATS_NO_BROWSER"):
        from cs2stats.browser import open_url
        threading.Timer(1.2, lambda: open_url(url)).start()  # en Chrome si está instalado
    app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
