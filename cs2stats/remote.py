"""Ver la app desde el móvil: un segundo servidor en la red de casa (WiFi), apagado por defecto.

El servidor normal sigue escuchando solo en este PC (127.0.0.1), así que CS2 y la app de escritorio no cambian.
Al activarlo en Configuración → Ver en el móvil se abre otro puerto en todas las interfaces, y solo entra quien
abra el enlace secreto del QR: ese enlace deja una cookie en el móvil. Cambiar la clave echa a los móviles que ya
habían entrado.
"""
import secrets
import socket
import threading

from . import config, db

KEY_ON = "movil_activo"
KEY_TOKEN = "movil_clave"
COOKIE = "cs2m"
PORT = config.PORT + 100          # 3130 en la app normal

_srv = None
_err = None
_tok = None
_lock = threading.Lock()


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
    return [ip for ip in ips if priv(ip)] or [ip for ip in ips if not ip.startswith("127.")]


def is_remote(environ):
    """¿La petición entró por el servidor del móvil?"""
    return str(environ.get("SERVER_PORT")) == str(PORT)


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
        return True


def stop():
    global _srv
    with _lock:
        srv, _srv = _srv, None
    if srv:
        threading.Thread(target=srv.shutdown, daemon=True).start()


def set_enabled(app, on):
    db.set_setting(KEY_ON, "1" if on else "0")
    if on:
        start(app)
    else:
        stop()


def status(with_qr=True):
    urls = [f"http://{ip}:{PORT}/m/{token()}" for ip in lan_ips()]
    out = {"on": enabled(), "running": running(), "error": _err, "port": PORT, "urls": urls}
    if with_qr and urls and running():
        from . import qr
        out["qr"] = qr.svg(urls[0])
    return out
