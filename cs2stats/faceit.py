"""FACEIT: tus partidas y tu perfil con la API oficial (Data API v4) y una clave tuya.

La clave se crea gratis en developers.faceit.com (Server side) y se guarda solo en este PC. Con el SteamID de la
cuenta elegida se busca tu perfil de FACEIT; luego se baja tu historial de CS2 y las estadísticas de cada
partida nueva, que entran en la app como partidas de modo «faceit» (Estadísticas, logros, niveles…).
Si una partida ya estaba (registrada en vivo, con su demo o desde csstats) se une a esa en vez de repetirse.

La API no da el ELO ganado o perdido en cada partida, solo el actual: la app lo apunta en cada sincronización y,
cuando entre dos lecturas hay una sola partida nueva, sabe cuánto ELO te dio esa partida.
Nada de esto toca el juego ni el anticheat de FACEIT: solo se habla con open.faceit.com.
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from . import db

API = "https://open.faceit.com/data/v4"
BAD_KEY = "FACEIT no acepta la clave: comprueba que es una clave «Server side» de developers.faceit.com"
KEY = "faceit_api_key"
GAME = "cs2"
MAX_STATS_PER_SYNC = 120       # partidas nuevas por sincronización (el resto, en la siguiente)
EVERY = 15 * 60                # sincronización automática

# Niveles de FACEIT en CS2 por ELO (desde, hasta)
LEVELS = [(1, 100, 500), (2, 501, 750), (3, 751, 900), (4, 901, 1050), (5, 1051, 1200),
          (6, 1201, 1350), (7, 1351, 1530), (8, 1531, 1750), (9, 1751, 2000), (10, 2001, None)]

_lock = threading.Lock()
_state = {"running": False, "message": None, "at": None, "error": None}


class FaceitError(Exception):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- clave y llamadas
def api_key():
    return (db.get_setting(KEY) or "").strip()


def set_key(k):
    k = (k or "").strip()
    db.set_setting(KEY, k)
    return k


def masked():
    k = api_key()
    return f"{k[:4]}…{k[-4:]}" if len(k) > 10 else ("••••" if k else "")


def _get(path, params=None, key=None):
    key = key or api_key()
    if not key:
        raise FaceitError("Falta la clave de la API de FACEIT")
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json",
                                               "User-Agent": "CS2-STATS"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403):
                raise FaceitError(BAD_KEY, e.code)
            if e.code in (429, 503) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise FaceitError(f"FACEIT respondió con un error ({e.code})", e.code)
        except urllib.error.URLError as e:
            raise FaceitError(f"No se pudo conectar con FACEIT ({e.reason})")
    raise FaceitError("FACEIT está saturado: se reintentará más tarde")


# ---------------------------------------------------------------- ayudas
def level_for(elo):
    for lv, lo, hi in LEVELS:
        if elo is not None and (hi is None or elo <= hi):
            return lv
    return None


def level_range(lv):
    for l, lo, hi in LEVELS:
        if l == lv:
            return lo, hi
    return None, None


def _num(v, cast=float):
    try:
        return cast(str(v).replace(",", ".").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _i(d, *keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            v = _num(d[k])
            if v is not None:
                return int(round(v))
    return None


def _steamid():
    return db.active_account() or db.get_setting("gsi_steamid")


def _pkey(sid):
    return f"faceit_perfil:{sid}"


def _elokey(sid):
    return f"faceit_elo:{sid}"


def cached_profile(sid=None):
    sid = sid or _steamid()
    try:
        return json.loads(db.get_setting(_pkey(sid)) or "null")
    except ValueError:
        return None


# ---------------------------------------------------------------- perfil
def fetch_profile(sid):
    p = _get("/players", {"game": GAME, "game_player_id": sid})
    if not p or not p.get("player_id"):
        return None
    g = (p.get("games") or {}).get(GAME) or {}
    life = None
    try:
        st = _get(f"/players/{p['player_id']}/stats/{GAME}") or {}
        life = {"lifetime": st.get("lifetime") or {}, "segments": [
            {"label": s.get("label"), "type": s.get("type"), "mode": s.get("mode"), "img": s.get("img_regular") or s.get("img_small"),
             "stats": s.get("stats") or {}} for s in (st.get("segments") or []) if (s.get("type") or "").lower() == "map"]}
    except FaceitError:
        pass
    return {"player_id": p["player_id"], "nickname": p.get("nickname"), "avatar": p.get("avatar"),
            "country": p.get("country"), "faceit_url": (p.get("faceit_url") or "").replace("{lang}", "es"),
            "elo": g.get("faceit_elo"), "level": g.get("skill_level"), "region": g.get("region"),
            "game_name": g.get("game_player_name"), "verified": p.get("verified"),
            "stats": life, "fetched_at": datetime.now().isoformat(timespec="seconds")}


# ---------------------------------------------------------------- partidas
def _history(pid, known):
    """Partidas terminadas de tu historial (de la más nueva a la más vieja) hasta la primera ya importada."""
    out, offset = [], 0
    while offset <= 1000:
        page = _get(f"/players/{pid}/history", {"game": GAME, "from": 0, "offset": offset, "limit": 100}) or {}
        items = page.get("items") or []
        stop = False
        for it in items:
            if it.get("match_id") in known:
                stop = True
                break
            if (it.get("status") or "").lower() == "finished":
                out.append(it)
        if stop or len(items) < 100:
            break
        offset += 100
    return out


def _my_team(item, pid):
    for fk, team in (item.get("teams") or {}).items():
        for p in team.get("players") or []:
            if p.get("player_id") == pid:
                return fk, p
    return None, None


def _parse(item, stats, pid, sid):
    """Una partida de FACEIT como fila de matches (o None si no hay estadísticas tuyas)."""
    rounds_ = (stats or {}).get("rounds") or []
    if not rounds_:
        return None
    r0 = rounds_[0]   # al mejor de 1 (lo normal en CS2); en un BO3 se toma el primer mapa
    rs = r0.get("round_stats") or {}
    mine = theirs = None
    me = None
    for t in r0.get("teams") or []:
        pl = next((p for p in t.get("players") or [] if p.get("player_id") == pid), None)
        score = _i(t.get("team_stats") or {}, "Final Score", "Score")
        if pl:
            me, mine = pl.get("player_stats") or {}, score
        else:
            theirs = score
    if me is None:
        return None
    if mine is None or theirs is None:   # «13 / 9» en round_stats
        sc = [int(x) for x in str(rs.get("Score", "")).replace(" ", "").split("/") if x.isdigit()]
        if len(sc) == 2:
            hi, lo = max(sc), min(sc)
            mine, theirs = (hi, lo) if _i(me, "Result") == 1 else (lo, hi)
    mine, theirs = mine or 0, theirs or 0
    res = _i(me, "Result")
    result = "W" if res == 1 or mine > theirs else "L" if mine < theirs or res == 0 else "T"
    if mine == theirs:
        result = "T"
    rounds = _i(rs, "Rounds") or (mine + theirs)
    k, d, a = _i(me, "Kills") or 0, _i(me, "Deaths") or 0, _i(me, "Assists") or 0
    adr = _num(me.get("ADR")) if me.get("ADR") not in (None, "") else None
    dmg = _i(me, "Damage")
    if dmg is None and adr is not None and rounds:
        dmg = round(adr * rounds)
    started = item.get("started_at") or item.get("finished_at")
    ended = item.get("finished_at") or started
    _, hist_me = _my_team(item, pid)
    return {
        "source": "faceit", "status": "finished", "mode": "faceit",
        "map": rs.get("Map") or None,
        "played_at": datetime.fromtimestamp(int(started)).isoformat(timespec="seconds") if started else None,
        "ended_at": datetime.fromtimestamp(int(ended)).isoformat(timespec="seconds") if ended else None,
        "my_steamid": sid, "my_name": (hist_me or {}).get("nickname"),
        "my_score": mine, "enemy_score": theirs, "result": result, "rounds": rounds,
        "kills": k, "deaths": d, "assists": a,
        "hs_kills": _i(me, "Headshots"), "damage": dmg,
        "utility_damage": _i(me, "Utility Damage"), "enemies_flashed": _i(me, "Enemies Flashed"),
        "mvps": _i(me, "MVPs") or 0,
        "k3": _i(me, "Triple Kills"), "k4": _i(me, "Quadro Kills"), "k5": _i(me, "Penta Kills"),
        "k2": _i(me, "Double Kills"),
        # Duelos iniciales: intentos («Entry Count») y ganados («Entry Wins»); sin los dos, nada
        **_entries(me),
        "clutch_won": _clutches(me),
        "rank_value": (hist_me or {}).get("skill_level"),
        "faceit_id": item.get("match_id"),
    }


def _entries(me):
    tried, won = _i(me, "Entry Count"), _i(me, "Entry Wins")
    if tried is None or won is None:
        return {}
    return {"opening_kills": won, "opening_deaths": max(0, tried - won)}


def _clutches(me):
    n = 0
    found = False
    for v in range(1, 6):
        x = _i(me, f"1v{v}Wins")
        if x is not None:
            found = True
            n += x
    return n if found else None


def _twin(m):
    """La misma partida ya guardada por otra vía (en vivo, demo o csstats)."""
    cands = db.q_all("""SELECT * FROM matches WHERE faceit_id IS NULL AND map=? AND my_score=? AND enemy_score=?
                        AND (my_steamid=? OR my_steamid IS NULL OR my_steamid='')""",
                     (m["map"], m["my_score"], m["enemy_score"], m["my_steamid"]))
    try:
        t = datetime.fromisoformat(m["played_at"])
    except (TypeError, ValueError):
        return None
    best = None
    for c in cands:
        if abs((c["kills"] or 0) - m["kills"]) > 2 or abs((c["deaths"] or 0) - m["deaths"]) > 2:
            continue
        try:
            dt = abs(datetime.fromisoformat(c["played_at"]) - t)
        except (TypeError, ValueError):
            continue
        # Las demos llevan la fecha de descarga, que puede ser días después
        if dt < timedelta(days=4) and (best is None or dt < best[0]):
            best = (dt, c)
    return best[1] if best else None


def _save(m):
    """Guarda una partida. Devuelve 'new' | 'merged' | 'known'."""
    if db.q_all("SELECT 1 FROM matches WHERE faceit_id=?", (m["faceit_id"],)):
        return "known"
    tw = _twin(m)
    if tw:
        upd = {"faceit_id": m["faceit_id"], "mode": "faceit", "rank_value": m["rank_value"]}
        if tw["source"] == "csstats":
            upd["played_at"] = m["played_at"]
        # Lo que la otra vía no tenía (las demos ya traen todo: no se pisa)
        for k in ("hs_kills", "damage", "utility_damage", "enemies_flashed", "k2", "k3", "k4", "k5", "opening_kills", "opening_deaths", "clutch_won"):
            if tw.get(k) is None and m.get(k) is not None:
                upd[k] = m[k]
        if not tw.get("mvps") and m.get("mvps"):
            upd["mvps"] = m["mvps"]
        db.update("matches", upd, "id=?", (tw["id"],))
        return "merged"
    db.insert("matches", {k: v for k, v in m.items() if v is not None})
    return "new"


# ---------------------------------------------------------------- sincronizar
def sync(sid=None, key=None):
    """Perfil + partidas nuevas de la cuenta. Devuelve un resumen."""
    sid = sid or _steamid()
    if not sid:
        raise FaceitError("Aún no hay ninguna cuenta de Steam elegida")
    if key:
        set_key(key)
    prof = fetch_profile(sid)
    if not prof:
        db.set_setting(_pkey(sid), json.dumps({"missing": True, "fetched_at": datetime.now().isoformat(timespec="seconds")}))
        return {"ok": True, "found": False, "new": 0, "merged": 0,
                "message": "No hay ninguna cuenta de FACEIT con esta cuenta de Steam"}
    known = {r["faceit_id"] for r in db.q_all("SELECT faceit_id FROM matches WHERE faceit_id IS NOT NULL")}
    items = _history(prof["player_id"], known)
    new = merged = skipped = 0
    left = 0
    for i, it in enumerate(reversed(items)):          # de la más vieja a la más nueva
        if i >= MAX_STATS_PER_SYNC:
            left = len(items) - i
            break
        st = _get(f"/matches/{it['match_id']}/stats")
        m = _parse(it, st, prof["player_id"], sid)
        if not m or not m.get("map"):
            skipped += 1
            continue
        r = _save(m)
        new += r == "new"
        merged += r == "merged"
        time.sleep(0.12)
    _log_elo(sid, prof, new + merged)
    db.set_setting(_pkey(sid), json.dumps(prof, ensure_ascii=False))
    msg = ("FACEIT: 1 partida nueva" if new == 1 else f"FACEIT: {new} partidas nuevas") +         ((", 1 unida a una que ya tenías" if merged == 1 else f", {merged} unidas a las que ya tenías") if merged else "")
    if left:
        msg += f" · faltan {left}, se bajarán en la siguiente sincronización"
    if new or merged:
        try:  # FACEIT no da rating: el 3.0 estimado con el marcador (misma escala que el de las demos)
            from . import ratingest
            ratingest.backfill()
        except Exception as e:
            print("[faceit] rating estimado:", e)
        try:
            from . import logros
            logros.check_async()
        except Exception:
            pass
    return {"ok": True, "found": True, "new": new, "merged": merged, "skipped": skipped, "left": left, "message": msg}


def _log_elo(sid, prof, n_new):
    """Apunta el ELO actual. Si desde la última lectura hay justo una partida nueva, le pone su ELO ganado."""
    elo = prof.get("elo")
    if elo is None:
        return
    try:
        log = json.loads(db.get_setting(_elokey(sid)) or "[]")
    except ValueError:
        log = []
    last = log[-1] if log else None
    latest = db.q_all("""SELECT id, faceit_id FROM matches WHERE faceit_id IS NOT NULL AND my_steamid=?
                         ORDER BY played_at DESC LIMIT 1""", (sid,))
    if last and last.get("elo") == elo and not n_new:
        return
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "elo": elo, "level": prof.get("level"),
             "match": latest[0]["faceit_id"] if latest else None}
    if last and latest and n_new == 1 and last.get("match") != entry["match"]:
        db.update("matches", {"faceit_elo": elo, "faceit_delta": elo - last["elo"]}, "id=?", (latest[0]["id"],))
    elif latest and not n_new and last and last.get("match") == entry["match"]:
        pass   # el ELO cambió sin partida nueva (ajuste de FACEIT): solo se apunta
    elif latest:
        db.update("matches", {"faceit_elo": elo}, "id=?", (latest[0]["id"],))
    log.append(entry)
    db.set_setting(_elokey(sid), json.dumps(log[-500:]))


def elo_log(sid=None):
    try:
        return json.loads(db.get_setting(_elokey(sid or _steamid())) or "[]")
    except ValueError:
        return []


# ---------------------------------------------------------------- en segundo plano
def state():
    return dict(_state)


def sync_async(sid=None, key=None):
    sid = sid or _steamid()

    def run():
        with _lock:
            if _state["running"]:
                return
            _state.update(running=True, error=None, message="Sincronizando con FACEIT…")
        try:
            r = sync(sid, key)
            _state.update(message=r["message"], error=None)
        except FaceitError as e:
            _state.update(error=str(e), message=None)
        except Exception as e:   # noqa: BLE001 — que un fallo raro no tumbe el hilo
            _state.update(error=f"Error inesperado: {e}", message=None)
        finally:
            _state.update(running=False, at=datetime.now().isoformat(timespec="seconds"))

    if _state["running"]:
        return False
    threading.Thread(target=run, name="faceit", daemon=True).start()
    return True


def start_background():
    def loop():
        time.sleep(60)
        while True:
            if api_key():
                sync_async()
            time.sleep(EVERY)
    threading.Thread(target=loop, name="faceit-bg", daemon=True).start()


# ---------------------------------------------------------------- panel
def panel():
    """Todo lo de la pestaña FACEIT para la cuenta elegida (las partidas salen de la vista por cuenta)."""
    sid = _steamid()
    prof = cached_profile(sid)
    ms = db.q("""SELECT id, map, played_at, result, my_score, enemy_score, kills, deaths, assists, hs_kills, damage, rounds,
                        mvps, k3, k4, k5, rank_value, rating, faceit_id, faceit_elo, faceit_delta, source
                 FROM matches WHERE status='finished' AND mode='faceit' ORDER BY played_at DESC""")
    out = {"has_key": bool(api_key()), "key": masked(), "steamid": sid, "state": state(),
           "profile": prof if prof and not prof.get("missing") else None, "missing": bool(prof and prof.get("missing")),
           "levels": [{"level": l, "from": lo, "to": hi} for l, lo, hi in LEVELS], "matches": ms[:30], "count": len(ms)}
    if prof and prof.get("elo") is not None:
        lv = level_for(prof["elo"])
        lo, hi = level_range(lv)
        out["next"] = {"level": lv, "from": lo, "to": hi, "need": (hi + 1 - prof["elo"]) if hi else None,
                       "drop": prof["elo"] - lo if lv and lv > 1 else None}
    # Totales y por mapa (de las partidas guardadas)
    def agg(rows):
        n = len(rows)
        if not n:
            return None
        k = sum(r["kills"] or 0 for r in rows)
        d = sum(r["deaths"] or 0 for r in rows)
        hs = [r for r in rows if r["hs_kills"] is not None]
        dm = [r for r in rows if r["damage"] is not None and r["rounds"]]
        w = sum(r["result"] == "W" for r in rows)
        return {"matches": n, "wins": w, "losses": sum(r["result"] == "L" for r in rows),
                "winrate": round(100 * w / n, 1), "kd": round(k / max(1, d), 2),
                "hs": round(100 * sum(r["hs_kills"] for r in hs) / max(1, sum(r["kills"] or 0 for r in hs)), 1) if hs else None,
                "adr": round(sum(r["damage"] for r in dm) / max(1, sum(r["rounds"] for r in dm)), 1) if dm else None,
                "kills_avg": round(k / n, 1)}
    out["totals"] = agg(ms)
    out["last20"] = agg(ms[:20])
    maps = {}
    for r in ms:
        maps.setdefault(r["map"] or "?", []).append(r)
    out["maps"] = sorted(({"map": mp, **agg(rows)} for mp, rows in maps.items()), key=lambda x: -x["matches"])
    # Racha actual y mejor
    cur, best, run, prev = 0, 0, 0, None
    for r in reversed(ms):
        if r["result"] == "W":
            run = run + 1 if prev == "W" else 1
        else:
            run = 0
        best = max(best, run)
        prev = r["result"]
    for r in ms:
        if r["result"] != ms[0]["result"]:
            break
        cur += 1
    out["streak"] = {"kind": ms[0]["result"] if ms else None, "n": cur, "best_win": best}
    out["form"] = [r["result"] for r in ms[:10]]
    # FACEIT frente a Premier (mismas cuentas)
    pr = db.q("""SELECT kills, deaths, hs_kills, damage, rounds, result FROM matches
                 WHERE status='finished' AND mode='premier'""")
    out["premier"] = agg(pr)
    out["elo_log"] = elo_log(sid)[-120:]
    return out
