"""Más datos de los jugadores de tu partida (tarjeta EN VIVO y «Jugadores»): su nivel de FACEIT y vuestro historial.

- FACEIT: con tu clave de la API (pestaña FACEIT) se busca el perfil de cada jugador por su SteamID. Se guarda
  12 h (y 3 días si no tiene FACEIT). Las búsquedas van por detrás: la lista sale al momento y el nivel aparece
  en el siguiente refresco.
- Historial: en cuántas de tus partidas (con demo) ha salido, contigo o contra ti, y cómo te fue.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import db

TTL, TTL_NONE = 12 * 3600, 3 * 86400
_pending = set()
_lock = threading.Lock()
_ready = [False]


def _table():
    if not _ready[0]:
        db.ex("CREATE TABLE IF NOT EXISTS faceit_players (steamid TEXT PRIMARY KEY, data TEXT, checked_at REAL)")
        _ready[0] = True


def _fetch(sid):
    from . import faceit
    try:
        p = faceit._get("/players", {"game": faceit.GAME, "game_player_id": sid})
        g = ((p or {}).get("games") or {}).get(faceit.GAME) or {}
        data = {"none": True} if not p or not p.get("player_id") else {
            "nickname": p.get("nickname"), "level": g.get("skill_level"), "elo": g.get("faceit_elo"),
            "url": (p.get("faceit_url") or "").replace("{lang}", "es"), "country": p.get("country")}
        db.ex("INSERT OR REPLACE INTO faceit_players (steamid, data, checked_at) VALUES (?, ?, ?)",
              (sid, json.dumps(data, ensure_ascii=False), time.time()))
    except Exception as e:   # sin red o clave mala: se reintenta en el siguiente refresco
        print("[rivales] faceit", sid, e)
    finally:
        with _lock:
            _pending.discard(sid)


def faceit_of(ids):
    """{steamid: datos de FACEIT o {"none": True}} con lo guardado; lo que falta se busca por detrás."""
    from . import faceit
    _table()
    ids = [str(i) for i in ids if i]
    if not ids:
        return {}, False
    ph = ",".join("?" * len(ids))
    rows = {r["steamid"]: r for r in db.q_all(f"SELECT * FROM faceit_players WHERE steamid IN ({ph})", ids)}
    out, todo, now = {}, [], time.time()
    for s in ids:
        r = rows.get(s)
        if r:
            d = json.loads(r["data"])
            out[s] = d
            if now - r["checked_at"] < (TTL_NONE if d.get("none") else TTL):
                continue
        todo.append(s)
    if todo and faceit.api_key():
        with _lock:
            todo = [s for s in todo if s not in _pending]
            _pending.update(todo)
        if todo:
            def run():
                with ThreadPoolExecutor(4) as ex:
                    list(ex.map(_fetch, todo))
            threading.Thread(target=run, name="rivales-faceit", daemon=True).start()
    with _lock:
        pending = any(s in _pending for s in ids)
    return out, pending


def history(ids, exclude=None):
    """{steamid: {matches, with, against, with_w, against_w, last}} en tus partidas con demo."""
    ids = [str(i) for i in ids if i]
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    rows = db.q(f"""SELECT p.steamid, p.my_team, m.result, m.played_at FROM match_players p JOIN matches m ON m.id = p.match_id
                    WHERE p.steamid IN ({ph}) AND p.is_me = 0 AND m.status='finished' AND m.id != ?""",
                ids + [exclude or -1])
    out = {}
    for r in rows:
        e = out.setdefault(r["steamid"], {"matches": 0, "with": 0, "against": 0, "with_w": 0, "against_w": 0, "last": None})
        e["matches"] += 1
        key = "with" if r["my_team"] else "against"
        e[key] += 1
        e[key + "_w"] += r["result"] == "W"
        if not e["last"] or (r["played_at"] or "") > e["last"]:
            e["last"] = r["played_at"]
    return out


def enrich(out):
    """Añade «faceit» e «history» a cada jugador (menos a ti) de una respuesta de sospecha.roster/live_roster."""
    from . import faceit
    ps = [p for p in out.get("players") or [] if not p.get("is_me") and p.get("steamid")]
    ids = [str(p["steamid"]) for p in ps]
    fc, pending = faceit_of(ids)
    hist = history(ids, (out.get("match") or {}).get("id"))
    # Cómo le va a cada uno en el mapa de la partida (FACEIT, Leetify o tus demos; ver scouting.py)
    onmap = {}
    mp = (out.get("match") or {}).get("map")
    if mp and ids:
        try:
            from . import scouting
            onmap = scouting.on_map(ids, mp)
        except Exception:
            import traceback
            traceback.print_exc()
    for p in ps:
        s = str(p["steamid"])
        f = fc.get(s)
        p["faceit"] = None if not f or f.get("none") else f
        p["history"] = hist.get(s)
        p["on_map"] = {**onmap[s], "map": mp} if s in onmap else None
    out["faceit_key"] = bool(faceit.api_key())
    out["faceit_pending"] = pending
    try:
        from . import scouting
        out["map_pending"] = bool(scouting._busy & set(ids))     # el mapa de algunos aún se está buscando
    except Exception:
        out["map_pending"] = False
    return out
