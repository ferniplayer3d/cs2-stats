"""Ver la app desde el móvil: un segundo servidor en la red de casa (WiFi), apagado por defecto.

El servidor normal sigue escuchando solo en este PC (127.0.0.1), así que CS2 y la app de escritorio no cambian.
Al activarlo en Configuración → Ver en el móvil se abre otro puerto en todas las interfaces. El móvil abre la
dirección corta (el nombre del PC, war-machine.local, o su IP) y escribe una vez el PIN que enseña el PC; el
enlace secreto del QR también sirve. Las dos cosas dejan en el móvil una cookie con la clave. Cambiar la clave
echa a los móviles que ya habían entrado; cambiar el PIN no.

En el puerto siguiente (3131) está lo mismo con candado, con un certificado que firma la propia app
(cs2stats/certs.py). Con el candado el móvil guarda lo que ve y lo enseña con el PC apagado (static/sw.js).
"""
import re
import secrets
import socket
import ssl
import struct
import threading
import time

from . import certs, config, db

KEY_ON = "movil_activo"
KEY_TOKEN = "movil_clave"
KEY_PIN = "movil_pin"
COOKIE = "cs2m"
PORT = config.PORT + 100          # 3130 en la app normal
HTTPS_PORT = PORT + 1             # 3131: lo mismo con candado
PIN_MIN, PIN_MAX = 4, 8

_srv = None
_err = None
_https = {"srv": None, "ctx": None, "err": None}
_tok = None
_lock = threading.Lock()
_plock = threading.Lock()


def token():
    global _tok
    if not _tok:
        _tok = db.get_setting(KEY_TOKEN)
        if not _tok:
            _tok = secrets.token_urlsafe(18)
            db.set_setting(KEY_TOKEN, _tok)
    return _tok


def new_token():
    global _tok
    _tok = secrets.token_urlsafe(18)
    db.set_setting(KEY_TOKEN, _tok)
    return _tok


def valid(t):
    return bool(t) and secrets.compare_digest(str(t), token())


# ---------- PIN: lo que se escribe en el móvil para entrar sin el QR ----------
def valid_pin_format(p):
    return isinstance(p, str) and p.isdigit() and PIN_MIN <= len(p) <= PIN_MAX


def pin():
    p = db.get_setting(KEY_PIN)
    return p if valid_pin_format(p) else set_pin()


def set_pin(p=None):
    """Guarda el PIN elegido o, sin él, uno al azar de 6 cifras."""
    if p is None:
        p = f"{secrets.randbelow(10 ** 6):06d}"
    if not valid_pin_format(p):
        raise ValueError("PIN no válido")
    db.set_setting(KEY_PIN, p)
    return p


# Intentos: 5 fallos seguidos desde un mismo móvil lo paran 10 minutos, y 20 fallos en una hora (de quien sea)
# cierran la entrada con PIN hasta que pase esa hora. Con 6 cifras eso son años para dar con él. El QR sigue valiendo.
IP_FAILS, IP_WAIT = 5, 600
ALL_FAILS, ALL_WINDOW = 20, 3600
_fails = {}      # ip -> (fallos seguidos, parado hasta)
_recent = []     # cuándo fueron los últimos fallos


def _global_wait(now):
    _recent[:] = [t for t in _recent if now - t < ALL_WINDOW]
    return int(_recent[0] + ALL_WINDOW - now) + 1 if len(_recent) >= ALL_FAILS else 0


def locked():
    """Segundos que le quedan a la entrada con PIN cerrada por demasiados fallos (0 = abierta)."""
    with _plock:
        return _global_wait(time.time())


def try_pin(ip, value):
    """Comprueba un PIN escrito en el móvil. Devuelve (resultado, segundos de espera, intentos que quedan);
    resultado es "ok", "wrong", "locked" o "format" (no son 4-8 cifras: ni cuenta como fallo)."""
    value = re.sub(r"[\s.-]", "", str(value or ""))
    now = time.time()
    with _plock:
        n, until = _fails.get(ip, (0, 0))
        wait = max(int(until - now) + 1 if until > now else 0, _global_wait(now))
        if wait:
            return "locked", wait, 0
        if not valid_pin_format(value):
            return "format", 0, IP_FAILS - n
        if secrets.compare_digest(value, pin()):
            _fails.pop(ip, None)
            return "ok", 0, 0
        n += 1
        _recent.append(now)
        if n >= IP_FAILS:
            _fails[ip] = (0, now + IP_WAIT)
            return "locked", IP_WAIT, 0
        _fails[ip] = (n, 0)
        gw = _global_wait(now)
        return ("locked", gw, 0) if gw else ("wrong", 0, IP_FAILS - n)


# ---------- Dirección corta: el nombre del PC en la red de casa ----------
_mdns = {"h": None, "t": 0.0, "ok": False}


def _mdns_answers(name, timeout=1.0):
    """¿Alguien (Windows mismo, normalmente) contesta por mDNS a «name»? Pregunta como lo haría el móvil."""
    labels = name.encode("ascii").split(b".")
    q = (struct.pack(">6H", 0, 0, 1, 0, 0, 0) + b"".join(bytes([len(x)]) + x for x in labels) + b"\0"
         + struct.pack(">HH", 1, 0x8001))      # registro A, respuesta directa
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.bind(("", 0))
            s.sendto(q, ("224.0.0.251", 5353))
            end = time.time() + timeout
            while time.time() < end:
                data, _ = s.recvfrom(2048)
                if len(data) > 12 and struct.unpack(">H", data[6:8])[0] and labels[0].lower() in data.lower():
                    return True
    except OSError:     # también el tiempo agotado
        pass
    return False


def host_name():
    """«war-machine.local» si Windows anuncia este PC por mDNS (se comprueba cada 10 minutos), si no None."""
    h = socket.gethostname().lower()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", h):
        return None
    now = time.time()
    if _mdns["h"] != h or now - _mdns["t"] > 600:
        _mdns.update(h=h, t=now, ok=_mdns_answers(h + ".local"))
    return h + ".local" if _mdns["ok"] else None


def lan_ips():
    """Direcciones IPv4 de este PC en la red de casa (la de la ruta por defecto primero)."""
    ips = []
    try:  # UDP sin enviar nada: solo pregunta al sistema qué interfaz usaría
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    priv = lambda ip: ip.startswith(("192.168.", "10.")) or (ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31)
    return [ip for ip in ips if priv(ip)] or [ip for ip in ips if not ip.startswith("127.") and not _is_ts_ip(ip)]


# ---------- Fuera de casa: Tailscale ----------
# Tailscale une el PC y el móvil en una red privada cifrada (con datos o en otra WiFi) sin abrir nada a internet.
# La app no lo instala ni lo maneja: solo lee su estado para enseñar la dirección por la que el móvil llega al PC.
TS_EXES = (r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe")
_ts = {"t": 0.0, "v": None}


def _is_ts_ip(ip):
    p = ip.split(".")
    return len(p) == 4 and p[0] == "100" and p[1].isdigit() and 64 <= int(p[1]) <= 127   # 100.64.0.0/10


def _ts_exe():
    import os
    import shutil
    return next((p for p in TS_EXES if os.path.exists(p)), None) or shutil.which("tailscale")


def _ts_run(*args, timeout=5):
    """Ejecuta el tailscale.exe del usuario sin ventana. Devuelve (código, texto de salida)."""
    import subprocess
    exe = _ts_exe()
    if not exe:
        return None, ""
    try:
        r = subprocess.run([exe, *args], capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:     # «serve» se queda esperando si falta permitirlo en la cuenta
        return -1, ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None, ""


def _serve_url():
    """https://… si Tailscale «serve» ya lleva a este puerto (HTTPS con certificado, solo dentro de tu red)."""
    import json
    code, out = _ts_run("serve", "status", "--json")
    try:
        j = json.loads(out[out.find("{"):]) if "{" in out else {}
    except ValueError:
        return None
    for hostport, web in (j.get("Web") or {}).items():
        h = ((web or {}).get("Handlers") or {}).get("/") or {}
        if re.search(rf"(127\.0\.0\.1|localhost):{PORT}/?$", str(h.get("Proxy") or "")):
            host, _, port = hostport.rpartition(":")
            return f"https://{host}" + ("" if port == "443" else f":{port}")
    return None


def _read_tailscale():
    import json
    if not _ts_exe():
        return {"installed": False}
    code, out = _ts_run("status", "--json")
    try:
        j = json.loads(out[out.find("{"):]) if "{" in out else {}
    except ValueError:
        j = {}
    state = j.get("BackendState") or "NoState"
    me = j.get("Self") or {}
    ip = next((x for x in me.get("TailscaleIPs") or [] if _is_ts_ip(x)), None)
    name = (me.get("DNSName") or "").rstrip(".").lower() or None
    if not (j.get("CurrentTailnet") or {}).get("MagicDNSEnabled", True):
        name = None
    running = state == "Running" and bool(ip)
    return {"installed": True, "running": running, "state": state, "ip": ip, "name": name,
            "https": _serve_url() if running else None}


def set_https(on):
    """Activa o quita el HTTPS de Tailscale para el servidor del móvil (tailscale serve). Con él el móvil entra
    con candado y puede guardar lo último que vio (static/sw.js). Devuelve {"ok", "url"|"need"|"message"}."""
    if not _ts_exe():
        return {"ok": False, "message": "Tailscale no está instalado en este PC"}
    if not on:
        _ts_run("serve", "--yes", "--https=443", "off", timeout=15)
        st = tailscale(fresh=True)
        return {"ok": not st.get("https"), "message": "" if not st.get("https") else "Tailscale no lo ha quitado"}
    code, out = _ts_run("serve", "--bg", "--yes", str(PORT), timeout=15)
    st = tailscale(fresh=True)
    if st.get("https"):
        return {"ok": True, "url": st["https"]}
    m = re.search(r"https://login\.tailscale\.com/\S+", out)
    if m:   # la primera vez hay que permitir HTTPS en la cuenta de Tailscale (lo hace el usuario en su navegador)
        return {"ok": False, "need": m.group(0).rstrip(".,)")}
    msg = " ".join(out.split())[-300:]
    return {"ok": False, "message": msg or "Tailscale no ha activado HTTPS"}


def tailscale(fresh=False):
    """Estado de Tailscale en este PC: {"installed", "running", "state", "ip", "name"}. Se lee cada 30 s."""
    now = time.time()
    if fresh or _ts["v"] is None or now - _ts["t"] > 30:
        _ts.update(t=now, v=_read_tailscale())
    return _ts["v"]


def away_addresses(ts=None):
    """Direcciones para entrar desde fuera de casa con Tailscale conectado en el móvil."""
    ts = ts or tailscale()
    if not ts.get("running"):
        return []
    if ts.get("https"):     # con HTTPS basta esa: además deja guardar lo visto y no depende del Firewall
        return [{"url": ts["https"], "kind": "https"}]
    out = [{"url": f"http://{ts['name']}:{PORT}", "kind": "name"}] if ts.get("name") else []
    return out + ([{"url": f"http://{ts['ip']}:{PORT}", "kind": "ip"}] if ts.get("ip") else [])


def is_remote(environ):
    """¿La petición entró por el servidor del móvil (con o sin candado)?"""
    return str(environ.get("SERVER_PORT")) in (str(PORT), str(HTTPS_PORT))


def is_home_https(environ):
    """¿Entró por el servidor con el certificado de la app?"""
    return str(environ.get("SERVER_PORT")) == str(HTTPS_PORT)


def running():
    return _srv is not None


def enabled():
    return db.get_setting(KEY_ON) == "1"


def start(app):
    global _srv, _err
    with _lock:
        if _srv:
            return True
        try:
            from werkzeug.serving import make_server
            srv = make_server("0.0.0.0", PORT, app, threaded=True)
        except OSError as e:
            _err = f"No se pudo abrir el puerto {PORT}: {e.strerror or e}"
            return False
        _srv, _err = srv, None
        threading.Thread(target=srv.serve_forever, name="movil", daemon=True).start()
        print(f"[móvil] app abierta en la red de casa, puerto {PORT}")
        _start_https(app)
        return True


def stop():
    global _srv
    with _lock:
        srv, _srv = _srv, None
        hs, _https["srv"], _https["ctx"] = _https["srv"], None, None
    for s in (srv, hs):
        if s:
            threading.Thread(target=s.shutdown, daemon=True).start()


# ---------- Con candado en casa: certificado propio de la app (cs2stats/certs.py) ----------
def https_names():
    """Nombre .local y las IP de casa para el certificado del servidor."""
    h = socket.gethostname().lower()
    names = [h + ".local"] if re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", h) else []
    return names, [ip for ip in lan_ips() if certs.permitted_ip(ip)]


def _tls_handler():
    from werkzeug.serving import WSGIRequestHandler

    class Handler(WSGIRequestHandler):
        timeout = 60     # una conexión que se abre y no habla no se queda el hilo para siempre
    return Handler


def _start_https(app):
    """Abre el puerto con candado. El saludo TLS se hace en el hilo de cada conexión (no en el que acepta): un
    móvil que aún no confía en el certificado, o que se queda callado, no frena a los demás."""
    if _https["srv"]:
        return
    try:
        certs.ensure(*https_names())
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(*certs.server_files())
        from werkzeug.serving import make_server
        srv = make_server("0.0.0.0", HTTPS_PORT, app, threaded=True, request_handler=_tls_handler())
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
        srv.ssl_context = ctx     # para que werkzeug marque las peticiones como https
    except (OSError, ValueError, ssl.SSLError) as e:
        _https["err"] = f"No se pudo abrir el puerto con candado ({HTTPS_PORT}): {getattr(e, 'strerror', None) or e}"
        print(f"[móvil] {_https['err']}")
        return
    _https.update(srv=srv, ctx=ctx, err=None)
    threading.Thread(target=srv.serve_forever, name="movil-https", daemon=True).start()
    threading.Thread(target=_renew_loop, args=(srv,), name="movil-cert", daemon=True).start()
    print(f"[móvil] con candado en el puerto {HTTPS_PORT}")


def _renew_loop(srv):
    """Cada media hora: si cambia la IP del PC o el certificado va a caducar, se hace otro y se carga en caliente
    (las conexiones nuevas ya lo usan). El móvil no nota nada: confía en la autoridad, no en este certificado."""
    while _https["srv"] is srv:
        time.sleep(1800)
        try:
            if certs.ensure(*https_names()) and _https["srv"] is srv:
                _https["ctx"].load_cert_chain(*certs.server_files())
        except (OSError, ValueError, ssl.SSLError) as e:
            print(f"[móvil] no se pudo renovar el certificado: {e}")


def home_https():
    """Estado del candado de casa para Configuración → Ver en el móvil."""
    names, ips = https_names()
    h = host_name()
    hosts = ([h] if h and h in names else []) + ips
    return {"running": _https["srv"] is not None, "error": _https["err"], "port": HTTPS_PORT,
            "addrs": [{"url": f"https://{x}:{HTTPS_PORT}", "kind": "ip" if x[0].isdigit() else "name"} for x in hosts],
            "setup": [f"http://{x}:{PORT}/certificado" for x in hosts], "ca": certs.ca_info()}


def set_enabled(app, on):
    db.set_setting(KEY_ON, "1" if on else "0")
    if on:
        start(app)
    else:
        stop()


def addresses():
    """Direcciones cortas para escribir en el móvil: el nombre del PC (si se anuncia) y luego sus IP."""
    out = []
    h = host_name()
    if h:
        out.append({"url": f"http://{h}:{PORT}", "kind": "name"})
    return out + [{"url": f"http://{ip}:{PORT}", "kind": "ip"} for ip in lan_ips()]


def status(with_qr=True, here=False, fresh=False):
    if here:   # desde el móvil no se enseñan ni la clave ni el PIN
        return {"on": enabled(), "running": running(), "here": True}
    urls = [f"http://{ip}:{PORT}/m/{token()}" for ip in lan_ips()]
    out = {"on": enabled(), "running": running(), "error": _err, "port": PORT, "urls": urls, "pin": pin(),
           "pin_len": [PIN_MIN, PIN_MAX], "addrs": addresses() if running() else [], "locked": locked(), "here": False}
    if running():
        out["home"] = home_https()
        ts = tailscale(fresh)
        out["tailscale"] = ts
        out["away"] = away_addresses(ts)
    if with_qr and urls and running():
        from . import qr
        out["qr"] = qr.svg(urls[0])
    return out
