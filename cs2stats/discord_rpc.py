"""Estado en Discord (Rich Presence): lo que ven tus amigos mientras juegas («Premier · Mirage · 9–7 · 14/8»).

Habla con el Discord de escritorio de este PC por su tubería local (\\\\.\\pipe\\discord-ipc-N): no hace falta
bot, token ni contraseña, solo el «Application ID» de una aplicación de Discord que crea el usuario (el nombre
de esa aplicación es lo que sale como «Jugando a …»). Nada sale de este PC salvo hacia el propio Discord.

Los datos salen del Game State Integration (cs2stats/gsi.py). Si CS2 está cerrado (sin datos en 2 minutos) o
la opción está apagada, el estado se borra. Discord deja cambiar el estado unas 5 veces cada 20 s: aquí se
manda solo cuando cambia algo y como mucho cada 4 s.
"""
import json
import os
import struct
import threading
import time
import uuid
from datetime import datetime

from . import db

KEY = "discord_rpc"
DEF = {"on": False, "appid": "", "map": True, "score": True, "kda": True, "premier": True, "menu": True, "profile": False}
STALE = 120          # sin datos del juego en este tiempo → CS2 cerrado
MIN_GAP = 4.0

MODES = {"competitive": "Competitivo", "premier": "Premier", "scrimcomp2v2": "Wingman", "wingman": "Wingman",
         "casual": "Casual", "deathmatch": "Deathmatch", "gungameprogressive": "Carrera de armamento",
         "armsrace": "Carrera de armamento", "custom": "Partida privada", "training": "Entrenamiento",
         "skirmish": "Escaramuza", "survival": "Zona de peligro", "retakes": "Retakes"}
MODES_EN = {"competitive": "Competitive", "premier": "Premier", "scrimcomp2v2": "Wingman", "wingman": "Wingman",
            "casual": "Casual", "deathmatch": "Deathmatch", "gungameprogressive": "Arms Race", "armsrace": "Arms Race",
            "custom": "Private match", "training": "Training", "skirmish": "Skirmish", "survival": "Danger Zone",
            "retakes": "Retakes"}

_st = {"conn": None, "ready": False, "error": "", "last_sent": None, "sent_at": 0.0, "showing": None,
       "user": None, "test_until": 0.0, "thread": None, "pid_ok": False}
_lock = threading.Lock()


# ------------------------------------------------------------------ ajustes
def opts():
    try:
        o = json.loads(db.get_setting(KEY) or "{}")
    except ValueError:
        o = {}
    return {**DEF, **{k: o[k] for k in DEF if k in o}}


def configure(body):
    o = opts()
    for k, v in DEF.items():
        if k in body:
            o[k] = bool(body[k]) if isinstance(v, bool) else str(body[k] or "").strip()
    if o["appid"] and not (o["appid"].isdigit() and 15 <= len(o["appid"]) <= 21):
        raise ValueError("El Application ID son solo números (unos 18 o 19): cópialo de «General Information» en Discord")
    db.set_setting(KEY, json.dumps(o))
    with _lock:
        _st["error"] = ""
        if not o["on"] or not o["appid"]:
            _clear_locked()
        elif _st["conn"] and _st.get("appid") != o["appid"]:
            _close_locked()              # otra aplicación: volver a saludar con el nuevo ID
        _st["last_sent"] = None          # que se mande otra vez con las nuevas opciones
    start()
    return status()


def status():
    o = opts()
    return {**o, "connected": bool(_st["conn"] and _st["ready"]), "error": _st["error"], "showing": _st["showing"],
            "closed": bool(_st.get("closed")) and not _st["conn"],
            "user": _st["user"], "windows": os.name == "nt"}


# ------------------------------------------------------------------ tubería de Discord
def _pipe_avail(f):
    """Bytes que esperan en la tubería (sin bloquear)."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    avail = wintypes.DWORD(0)
    ok = ctypes.windll.kernel32.PeekNamedPipe(wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno())), None, 0, None,
                                              ctypes.byref(avail), None)
    if not ok:
        raise OSError("tubería cerrada")
    return avail.value


def _send(op, data):
    f = _st["conn"]
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    f.write(struct.pack("<II", op, len(raw)) + raw)
    f.flush()


def _recv(timeout=5.0):
    """Lee un mensaje entero de Discord; None si no llega a tiempo."""
    f = _st["conn"]
    end = time.time() + timeout
    while _pipe_avail(f) < 8:
        if time.time() > end:
            return None
        time.sleep(0.05)
    op, n = struct.unpack("<II", f.read(8))
    body = b""
    while len(body) < n:
        if _pipe_avail(f) == 0:
            if time.time() > end:
                raise OSError("respuesta cortada")
            time.sleep(0.02)
            continue
        body += f.read(min(n - len(body), _pipe_avail(f)))
    try:
        return op, json.loads(body.decode("utf-8") or "null")
    except ValueError:
        return op, None


def _reply(nonce=None, timeout=5.0):
    """Espera la respuesta (contesta a los PING por el camino)."""
    while True:
        r = _recv(timeout)
        if r is None:
            return None
        op, d = r
        if op == 3:                       # PING → PONG
            _send(4, d)
            continue
        if op == 2:                       # Discord cierra: ID mal, etc.
            raise ConnectionError((d or {}).get("message") or "Discord cerró la conexión")
        if nonce is None or (d or {}).get("nonce") == nonce:
            return d


def _connect_locked(appid):
    last = ""
    _st["closed"] = True
    for i in range(10):
        path = rf"\\.\pipe\discord-ipc-{i}"
        try:
            f = open(path, "r+b", buffering=0)
        except OSError:
            continue
        _st["conn"] = f
        _st["closed"] = False
        try:
            _send(0, {"v": 1, "client_id": appid})
            d = _reply(None, 6.0)
            if not d or d.get("evt") != "READY":
                raise ConnectionError("Discord no respondió")
            u = (d.get("data") or {}).get("user") or {}
            _st.update(ready=True, appid=appid, error="", user=u.get("global_name") or u.get("username"))
            return True
        except ConnectionError as e:
            msg = str(e)
            last = "Discord no reconoce ese Application ID" if "client" in msg.lower() or "invalid" in msg.lower() else msg
            _close_locked()
        except OSError as e:
            last = f"No se pudo hablar con Discord ({e})"
            _close_locked()
    _st["error"] = last
    return False


def _close_locked():
    f = _st["conn"]
    _st.update(conn=None, ready=False, showing=None, last_sent=None)
    if f:
        try:
            f.close()
        except OSError:
            pass


def _set_locked(activity):
    nonce = uuid.uuid4().hex
    _send(1, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), **({"activity": activity} if activity else {})},
              "nonce": nonce})
    d = _reply(nonce, 6.0)
    if d and d.get("evt") == "ERROR":
        raise ValueError((d.get("data") or {}).get("message") or "Discord rechazó el estado")
    _st["sent_at"] = time.time()
    _st["last_sent"] = activity
    _st["showing"] = _describe(activity)


def _clear_locked():
    if _st["conn"] and _st["ready"] and _st["last_sent"] is not None:
        try:
            _set_locked(None)
        except (OSError, ValueError, ConnectionError):
            _close_locked()
    _st["showing"] = None


def _describe(a):
    if not a:
        return None
    return " · ".join(x for x in (a.get("details"), a.get("state")) if x)


# ------------------------------------------------------------------ qué enseñar
def _en():
    try:
        from . import i18n
        return i18n.lang() == "en"
    except Exception:
        return False


def _map_name(m):
    m = str(m or "")
    for p in ("de_", "cs_", "ar_", "dz_", "gd_", "workshop/"):
        if m.startswith(p):
            m = m[len(p):]
    return m.replace("_", " ").title() if m else ""


def _premier():
    r = db.q1("SELECT premier_new FROM matches WHERE premier_new IS NOT NULL ORDER BY played_at DESC LIMIT 1")
    return r["premier_new"] if r else None


def _num(v, en):
    s = f"{int(v):,}"
    return s if en else s.replace(",", ".")


def _epoch(iso):
    try:
        return int(datetime.fromisoformat(iso).timestamp())
    except (TypeError, ValueError):
        return None


def build(o=None):
    """El estado que toca ahora según lo que manda CS2, o None si no hay que enseñar nada."""
    from . import gsi
    o = o or opts()
    en = _en()
    last = gsi.live.get("last")
    if not last or (datetime.now() - datetime.fromisoformat(last)).total_seconds() > STALE:
        return None                                       # CS2 cerrado
    p = gsi.live.get("payload") or {}
    m = p.get("map")
    act = {}
    if o.get("profile"):
        sid = str((p.get("provider") or {}).get("steamid") or "")
        if sid.isdigit():
            act["buttons"] = [{"label": "Steam profile" if en else "Perfil de Steam", "url": f"https://steamcommunity.com/profiles/{sid}"}]
    if not m:
        if not o.get("menu"):
            return None
        act["details"] = "In the menu" if en else "En el menú"
        r = db.q1("""SELECT map, my_score, enemy_score, result FROM matches WHERE status='finished' AND result IS NOT NULL
                     ORDER BY played_at DESC LIMIT 1""")
        bits = []
        if r:
            res = {"W": "Win" if en else "Victoria", "L": "Loss" if en else "Derrota", "T": "Draw" if en else "Empate"}.get(r["result"] or "", "")
            bits.append((("Last: " if en else "Última: ") + f"{res} {r['my_score']}–{r['enemy_score']}"
                         + (f" en {_map_name(r['map'])}" if o.get("map") and not en else f" on {_map_name(r['map'])}" if o.get("map") else "")))
        pr = _premier() if o.get("premier") else None
        if pr:
            bits.append(f"Premier {_num(pr, en)}")
        if bits:
            act["state"] = " · ".join(bits)[:128]
        return act
    mode = str(m.get("mode") or "")
    team = ((gsi.live.get("me") or {}).get("team") or "").upper()
    ct, t = (m.get("team_ct") or {}).get("score", 0), (m.get("team_t") or {}).get("score", 0)
    mine, theirs = (ct, t) if team == "CT" else (t, ct) if team == "T" else (None, None)
    head = (MODES_EN if en else MODES).get(mode, mode.title() or ("Playing" if en else "Jugando"))
    if o.get("map"):
        head += " · " + _map_name(m.get("name"))
    act["details"] = head[:128]
    parts = []
    phase = m.get("phase")
    if phase == "warmup":
        parts.append("Warmup" if en else "Calentamiento")
    elif o.get("score") and mine is not None:
        parts.append(f"{mine}–{theirs}")
    pl = p.get("player") or {}
    me_id = str((p.get("provider") or {}).get("steamid") or "")
    if o.get("kda") and str(pl.get("steamid")) == me_id:
        ms = pl.get("match_stats") or {}
        if ms:
            parts.append(f"{ms.get('kills', 0)}/{ms.get('deaths', 0)}/{ms.get('assists', 0)}")
    # CS2 no distingue Premier de Competitivo en estos datos: tu puntuación va aparte y con su nombre
    pr = _premier() if o.get("premier") and mode in ("competitive", "premier") else None
    if pr:
        parts.append(f"Premier {_num(pr, en)}")
    if parts:
        act["state"] = " · ".join(parts)[:128]
    gid = gsi._state.get("match_id")
    if gid:
        row = db.q1("SELECT played_at FROM matches WHERE id=?", (gid,))
        ts = _epoch(row["played_at"]) if row else None
        if ts:
            act["timestamps"] = {"start": ts}
    return act


# ------------------------------------------------------------------ hilo
def _tick():
    o = opts()
    with _lock:
        if not o["on"] or not o["appid"] or os.name != "nt":
            if _st["conn"]:
                _clear_locked()
                _close_locked()
            return
        if time.time() < _st["test_until"]:
            return                                        # se está enseñando la prueba
        want = build(o)
        if want is None and _st["conn"] is None:
            return                                        # nada que enseñar: ni siquiera conectar
        if _st["conn"] is None and not _connect_locked(o["appid"]):
            return
        if want == _st["last_sent"] or time.time() - _st["sent_at"] < MIN_GAP:
            return
        try:
            _set_locked(want)
            _st["error"] = ""
        except ValueError as e:
            _st["error"] = str(e)
            _st["last_sent"] = want                       # no insistir con lo mismo
        except (OSError, ConnectionError):
            _close_locked()                               # Discord cerrado: se reintenta solo


def _loop():
    while True:
        try:
            _tick()
        except Exception as e:                            # nunca tirar el hilo
            print("[discord-rpc]", e)
            with _lock:
                _close_locked()
        time.sleep(3 if _st["conn"] else 10)


def start():
    if _st["thread"] and _st["thread"].is_alive():
        return
    th = threading.Thread(target=_loop, name="discord-rpc", daemon=True)
    _st["thread"] = th
    th.start()


def test():
    """Enseña un estado de prueba unos 20 s (y dice si Discord lo aceptó)."""
    o = opts()
    if not o["appid"]:
        return {"ok": False, "message": "Pega primero el Application ID"}
    if os.name != "nt":
        return {"ok": False, "message": "Solo funciona en Windows"}
    en = _en()
    with _lock:
        if _st["conn"] is None and not _connect_locked(o["appid"]):
            return {"ok": False, "message": _st["error"] or "Discord no está abierto en este PC: ábrelo y vuelve a probar"}
        act = {"details": "Testing CS2 STATS" if en else "Probando CS2 STATS",
               "state": "Premier · Mirage · 9–7" if o.get("map") else "9–7",
               "timestamps": {"start": int(time.time())}}
        try:
            _set_locked(act)
        except (OSError, ConnectionError) as e:
            _close_locked()
            return {"ok": False, "message": f"Discord se cerró ({e})"}
        except ValueError as e:
            return {"ok": False, "message": str(e)}
        _st["test_until"] = time.time() + 20
        _st["last_sent"] = {"_test": True}                # que después se vuelva al estado real
    start()
    return {"ok": True, "message": "Mira tu perfil en Discord: sale el estado de prueba unos 20 segundos", "user": _st["user"]}
