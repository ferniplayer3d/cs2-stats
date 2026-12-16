"""Candado (HTTPS) para ver la app en el móvil en la red de casa, sin nada externo.

Safari solo deja guardar lo visto (static/sw.js) en páginas con candado. Para no depender de Tailscale ni de
ninguna web, la app crea una vez su propia autoridad de certificados y con ella firma el certificado del servidor
del móvil (cs2stats/remote.py, puerto 3131). El usuario instala la autoridad en el móvil (Safari → Ajustes →
confiar en ella) y desde entonces https://war-machine.local:3131 tiene candado.

- La autoridad solo vale para nombres de casa (.local) y direcciones de red privada: lleva una restricción de
  nombres crítica (RFC 5280), así que el móvil no la aceptaría para ninguna web de internet.
- Las claves privadas solo están en data\\movil_https (fuera de Git). Todo en Python puro: RSA de 2048 bits y
  SHA-256, como piden Apple y Android.
- El certificado del servidor dura 397 días (Apple acepta 825 como mucho) y se renueva solo un mes antes, o al
  cambiar el nombre o la IP del PC. La autoridad dura 10 años y no cambia, así que el móvil no hay que tocarlo.
"""
import base64
import hashlib
import ipaddress
import json
import secrets
import threading
from datetime import datetime, timedelta, timezone

from . import config

DIR = config.DATA_DIR / "movil_https"
CA_DAYS = 3650
LEAF_DAYS = 397
RENEW_DAYS = 30
NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
DOMAIN = "local"
E = 65537
_lock = threading.Lock()


# ---------- DER (lo justo para escribir certificados X.509) ----------
def _len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _tlv(tag, body):
    return bytes([tag]) + _len(len(body)) + body


def _seq(*items):
    return _tlv(0x30, b"".join(items))


def _set(*items):
    return _tlv(0x31, b"".join(items))


def _int(n):
    return _tlv(0x02, n.to_bytes(n.bit_length() // 8 + 1, "big"))


def _oid(s):
    a = [int(x) for x in s.split(".")]
    out = bytes([40 * a[0] + a[1]])
    for v in a[2:]:
        enc = [v & 0x7F]
        v >>= 7
        while v:
            enc.append(0x80 | (v & 0x7F))
            v >>= 7
        out += bytes(reversed(enc))
    return _tlv(0x06, out)


def _bits(b):
    return _tlv(0x03, b"\x00" + b)


def _flags(byte):
    """BIT STRING de opciones (KeyUsage): en DER no lleva los bits a cero del final."""
    unused = 0
    while byte and not byte >> unused & 1:
        unused += 1
    return _tlv(0x03, bytes([unused, byte]))


def _time(dt):
    if dt.year < 2050:
        return _tlv(0x17, dt.strftime("%y%m%d%H%M%SZ").encode())
    return _tlv(0x18, dt.strftime("%Y%m%d%H%M%SZ").encode())


_NULL = b"\x05\x00"
_TRUE = b"\x01\x01\xff"
_SHA256_RSA = _seq(_oid("1.2.840.113549.1.1.11"), _NULL)


def _name(cn):
    return _seq(_set(_seq(_oid("2.5.4.10"), _tlv(0x0C, b"CS2 STATS"))),
                _set(_seq(_oid("2.5.4.3"), _tlv(0x0C, cn.encode()))))


def _ext(oid, value, critical=False):
    return _seq(_oid(oid), *([_TRUE] if critical else []), _tlv(0x04, value))


def _read(der, i=0):
    """(etiqueta, contenido, siguiente) de un elemento DER."""
    tag, n = der[i], der[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n, i = int.from_bytes(der[i:i + k], "big"), i + k
    return tag, der[i:i + n], i + n


# ---------- RSA ----------
_SMALL = [p for p in range(3, 2000, 2) if all(p % q for q in range(3, int(p ** .5) + 1, 2))]


def _probable_prime(n, rounds=40):
    for p in _SMALL:
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while not d & 1:
        d >>= 1
        s += 1
    for _ in range(rounds):     # Miller-Rabin
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits):
    while True:
        n = secrets.randbits(bits) | (3 << (bits - 2)) | 1   # los dos bits altos a 1: n = p·q tiene 2048 bits justos
        if n % E != 1 and _probable_prime(n):
            return n


def _new_key():
    while True:
        p, q = _prime(1024), _prime(1024)
        if p != q:
            n = p * q
            return {"n": n, "e": E, "d": pow(E, -1, (p - 1) * (q - 1)), "p": p, "q": q}


def _key_pem(k):
    d, p, q = k["d"], k["p"], k["q"]
    der = _seq(*map(_int, (0, k["n"], k["e"], d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))))
    return _pem("RSA PRIVATE KEY", der)


def _key_load(pem):
    der, out, i = _unpem(pem), [], 0
    _, body, _ = _read(der)
    while i < len(body):
        _, v, i = _read(body, i)
        out.append(int.from_bytes(v, "big"))
    return {"n": out[1], "e": out[2], "d": out[3], "p": out[4], "q": out[5]}


def _spki(k):
    return _seq(_seq(_oid("1.2.840.113549.1.1.1"), _NULL), _bits(_seq(_int(k["n"]), _int(k["e"]))))


def _key_id(k):
    return hashlib.sha1(_seq(_int(k["n"]), _int(k["e"]))).digest()


_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _sign(k, data):
    """RSASSA-PKCS1-v1_5 con SHA-256."""
    size = (k["n"].bit_length() + 7) // 8
    t = _DIGEST_INFO + hashlib.sha256(data).digest()
    m = int.from_bytes(b"\x00\x01" + b"\xff" * (size - len(t) - 3) + b"\x00" + t, "big")
    s = pow(m, k["d"], k["n"])
    if pow(s, k["e"], k["n"]) != m:
        raise ValueError("firma RSA incorrecta")
    return s.to_bytes(size, "big")


# ---------- PEM ----------
def _pem(label, der):
    b = base64.b64encode(der).decode()
    return f"-----BEGIN {label}-----\n" + "\n".join(b[i:i + 64] for i in range(0, len(b), 64)) + f"\n-----END {label}-----\n"


def _unpem(text):
    return base64.b64decode("".join(l for l in text.strip().splitlines() if not l.startswith("-----")))


# ---------- Certificados ----------
def _cert(subject, issuer, key, signer, days, exts):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    tbs = _seq(b"\xa0\x03\x02\x01\x02",                         # versión 3
               _int(secrets.randbits(127) | 1 << 126),           # número de serie al azar, positivo
               _SHA256_RSA, _name(issuer),
               _seq(_time(now - timedelta(days=1)), _time(now + timedelta(days=days))),
               _name(subject), _spki(key),
               _tlv(0xA3, _seq(*exts)))
    return _seq(tbs, _SHA256_RSA, _bits(_sign(signer, tbs)))


def _ca_cert(cn, key):
    kid = _key_id(key)
    permitted = [_seq(_tlv(0x82, DOMAIN.encode()))]
    permitted += [_seq(_tlv(0x87, n.network_address.packed + n.netmask.packed)) for n in NETS]
    return _cert(cn, cn, key, key, CA_DAYS, [
        _ext("2.5.29.19", _seq(_TRUE, _int(0)), True),                       # es autoridad, sin intermedias
        _ext("2.5.29.15", _flags(0x06), True),                             # firmar certificados y CRL
        _ext("2.5.29.14", _tlv(0x04, kid)),
        _ext("2.5.29.30", _seq(_tlv(0xA0, b"".join(permitted))), True),     # solo .local y redes privadas
    ])


def _leaf_cert(names, ips, key, ca_cn, ca_key):
    san = [_tlv(0x82, n.encode()) for n in names] + [_tlv(0x87, ipaddress.ip_address(ip).packed) for ip in ips]
    return _cert(names[0] if names else ips[0], ca_cn, key, ca_key, LEAF_DAYS, [
        _ext("2.5.29.19", _seq(), True),
        _ext("2.5.29.15", _flags(0xA0), True),                             # firma digital y cifrado de claves
        _ext("2.5.29.37", _seq(_oid("1.3.6.1.5.5.7.3.1"))),                  # servidor web
        _ext("2.5.29.17", _seq(*san)),
        _ext("2.5.29.14", _tlv(0x04, _key_id(key))),
        _ext("2.5.29.35", _seq(_tlv(0x80, _key_id(ca_key)))),
    ])


def permitted_ip(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.version == 4 and any(a in n for n in NETS)


def permitted_name(n):
    return n.endswith("." + DOMAIN) and all(0 < len(p) < 64 for p in n.split("."))


def _ca():
    """Autoridad de la app: la crea la primera vez. Devuelve (nombre, clave)."""
    DIR.mkdir(parents=True, exist_ok=True)
    kf, cf, mf = DIR / "ca.key", DIR / "ca.crt", DIR / "ca.json"
    if kf.is_file() and cf.is_file() and mf.is_file():
        return json.loads(mf.read_text("utf-8"))["cn"], _key_load(kf.read_text("ascii"))
    import socket
    cn = f"CS2 STATS ({socket.gethostname().upper()[:40]})"
    key = _new_key()
    kf.write_text(_key_pem(key), "ascii")
    cf.write_text(_pem("CERTIFICATE", _ca_cert(cn, key)), "ascii")
    mf.write_text(json.dumps({"cn": cn}), "utf-8")
    for f in ("server.crt", "server.key", "server.json"):   # lo firmado por una autoridad anterior ya no vale
        (DIR / f).unlink(missing_ok=True)
    return cn, key


def ensure(names, ips):
    """Crea lo que falte y renueva el certificado del servidor si caduca en menos de un mes o han cambiado el
    nombre o las IP del PC. Devuelve True si el del servidor ha cambiado (hay que volver a cargarlo)."""
    names = [n for n in names if permitted_name(n)]
    ips = [ip for ip in ips if permitted_ip(ip)]
    if not names and not ips:
        raise ValueError("No encuentro el nombre ni la IP de este PC en la red de casa")
    with _lock:
        ca_cn, ca_key = _ca()
        mf = DIR / "server.json"
        try:
            meta = json.loads(mf.read_text("utf-8"))
        except (OSError, ValueError):
            meta = {}
        left = datetime.fromisoformat(meta["until"]) - datetime.now(timezone.utc) if meta.get("until") else timedelta(0)
        if meta.get("names") == names and meta.get("ips") == ips and left > timedelta(days=RENEW_DAYS) \
                and (DIR / "server.crt").is_file() and (DIR / "server.key").is_file():
            return False
        kf = DIR / "server.key"
        key = _key_load(kf.read_text("ascii")) if kf.is_file() else _new_key()
        kf.write_text(_key_pem(key), "ascii")
        (DIR / "server.crt").write_text(_pem("CERTIFICATE", _leaf_cert(names, ips, key, ca_cn, ca_key)), "ascii")
        until = datetime.now(timezone.utc) + timedelta(days=LEAF_DAYS)
        mf.write_text(json.dumps({"names": names, "ips": ips, "until": until.isoformat()}), "utf-8")
        return True


def server_files():
    return str(DIR / "server.crt"), str(DIR / "server.key")


def ca_der():
    """La autoridad en DER, para descargarla en el móvil. None si aún no existe."""
    f = DIR / "ca.crt"
    return _unpem(f.read_text("ascii")) if f.is_file() else None


def ca_info():
    """{"name", "sha256"} de la autoridad (lo que el móvil enseña al instalarla), o None."""
    der = ca_der()
    if not der:
        return None
    try:
        cn = json.loads((DIR / "ca.json").read_text("utf-8"))["cn"]
    except (OSError, ValueError, KeyError):
        cn = "CS2 STATS"
    return {"name": cn, "sha256": " ".join(f"{b:02X}" for b in hashlib.sha256(der).digest())}
