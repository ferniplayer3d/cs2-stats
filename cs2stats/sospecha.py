"""Índice de sospecha de trampas de los jugadores de una partida (0 = limpio, 100 = baneado).

Fuentes (solo lectura de datos públicos, nada toca CS2):
- Steam Web API con tu clave: baneos VAC / de juego (GetPlayerBans) y perfil (GetPlayerSummaries:
  antigüedad de la cuenta, perfil privado, avatar y nombre).
- API pública de Leetify (sin clave): baneos que conoce, puntería, preaim, tiempo de reacción y
  % de disparos a la cabeza. Solo tiene datos de quien se ha registrado en Leetify.

El porcentaje NO es una prueba: un baneo es un hecho (100 %); el resto son señales que suman.
Las referencias se miden con profesionales (s1mple: preaim 7,2°, reacción 447 ms, cabeza 31,7 %),
así que un jugador muy bueno pero legal queda por debajo de los umbrales.
"""
import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import db

UA = {"User-Agent": "cs2stats-local"}
LEETIFY = "https://api-public.cs-prod.leetify.com/v3/profile?steam64_id={}"
STEAM = "https://api.steampowered.com/ISteamUser/{}/?key={}&steamids={}"
TTL = 12 * 3600          # cada perfil se vuelve a consultar como mucho cada 12 h
_lock = threading.Lock()


def _ensure_table():
    db.ex("CREATE TABLE IF NOT EXISTS player_checks (steamid TEXT PRIMARY KEY, data TEXT, checked_at REAL)")


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _leetify(sid):
    try:
        return _get(LEETIFY.format(sid))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"_missing": True}       # no está registrado en Leetify (o lo tiene oculto)
        return {"_error": f"HTTP {e.code}"}
    except Exception as e:
        return {"_error": str(e)[:80]}


def _steam(ids):
    """{steamid: {"bans": {...}, "summary": {...}}} para hasta 100 jugadores de golpe."""
    key = db.get_setting("steam_webapi_key")
    out = {s: {} for s in ids}
    if not key or not ids:
        return out, bool(key)
    joined = ",".join(ids)
    try:
        for p in _get(STEAM.format("GetPlayerBans/v1", key, joined)).get("players", []):
            out.setdefault(str(p.get("SteamId")), {})["bans"] = p
    except Exception as e:
        print("[sospecha] bans", e)
    try:
        for p in (_get(STEAM.format("GetPlayerSummaries/v2", key, joined)).get("response") or {}).get("players", []):
            out.setdefault(str(p.get("steamid")), {})["summary"] = p
    except Exception as e:
        print("[sospecha] summaries", e)
    return out, True


def score(steam, lee):
    """(porcentaje 0–100 o None si no hay datos, lista de motivos legibles)."""
    reasons, pts, known = [], 0, False
    bans = steam.get("bans")
    if bans:
        known = True
        vac, game = bans.get("NumberOfVACBans") or 0, bans.get("NumberOfGameBans") or 0
        if vac or game:
            days = bans.get("DaysSinceLastBan") or 0
            what = " y ".join(x for x in (f"{vac} VAC" if vac else "", f"{game} de juego" if game else "") if x)
            reasons.append(f"Baneo en Steam: {what} (hace {days:,} días)".replace(",", "."))
            return (100 if days <= 365 else 85 if days <= 3 * 365 else 70), reasons
    if lee and not lee.get("_missing") and not lee.get("_error"):
        known = True
        if lee.get("bans"):
            reasons.append("Leetify lo tiene marcado como baneado")
            return 100, reasons
        st, rt = lee.get("stats") or {}, lee.get("rating") or {}
        n = lee.get("total_matches") or 0
        if n >= 10:
            pre, react, head, aim = st.get("preaim"), st.get("reaction_time_ms"), st.get("accuracy_head"), rt.get("aim")
            if pre is not None:
                if pre <= 4: pts += 35; reasons.append(f"Preaim de {pre:.1f}° (los pros rondan 6–7°)")
                elif pre <= 5.5: pts += 20; reasons.append(f"Preaim muy bajo: {pre:.1f}°")
                elif pre <= 6.5: pts += 8
            if react is not None:
                if react <= 300: pts += 25; reasons.append(f"Reacción de {react:.0f} ms (los pros rondan 450 ms)")
                elif react <= 380: pts += 12; reasons.append(f"Reacción muy rápida: {react:.0f} ms")
            if head is not None:
                if head >= 40: pts += 20; reasons.append(f"{head:.0f} % de disparos a la cabeza")
                elif head >= 33: pts += 10; reasons.append(f"Mucha puntería a la cabeza: {head:.0f} %")
            if aim is not None and aim >= 98 and n < 100:
                pts += 10; reasons.append(f"Puntería {aim:.0f}/100 con solo {n} partidas")
        elif n:
            reasons.append(f"Solo {n} partidas en Leetify (pocos datos)")
    elif lee and lee.get("_missing"):
        reasons.append("No está en Leetify (o tiene el perfil oculto)")
    summ = steam.get("summary")
    if summ:
        known = True
        created = summ.get("timecreated")
        if created:
            days = (time.time() - created) / 86400
            if days < 180: pts += 15; reasons.append(f"Cuenta de Steam con {days:.0f} días")
            elif days < 365: pts += 8; reasons.append("Cuenta de Steam de menos de un año")
        if summ.get("communityvisibilitystate") != 3:
            pts += 10; reasons.append("Perfil de Steam privado")
    if not known:
        return None, reasons or ["Sin datos"]
    if not reasons:
        reasons.append("Nada sospechoso")
    return min(99, pts), reasons


def _cached(ids):
    _ensure_table()
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    rows = db.q(f"SELECT steamid, data, checked_at FROM player_checks WHERE steamid IN ({marks})", tuple(ids))
    now = time.time()
    return {r["steamid"]: json.loads(r["data"]) for r in rows if now - (r["checked_at"] or 0) < TTL}


def check(steamids, force=False):
    """{steamid: {"pct", "reasons", "name", "avatar", "leetify": {...resumen}, "profile"}}"""
    ids = [str(s) for s in dict.fromkeys(steamids) if s and str(s).isdigit() and len(str(s)) >= 15]
    with _lock:
        got = {} if force else _cached(ids)
        todo = [s for s in ids if s not in got]
        if todo:
            steam, has_key = _steam(todo)
            with ThreadPoolExecutor(max_workers=4) as ex:
                lees = dict(zip(todo, ex.map(_leetify, todo)))
            for s in todo:
                lee, st = lees.get(s) or {}, steam.get(s) or {}
                pct, reasons = score(st, lee)
                if not has_key:
                    reasons.append("Sin clave de la Steam Web API: no se comprueban los baneos de Steam")
                sm, ls = st.get("summary") or {}, lee.get("stats") or {}
                item = {
                    "pct": pct, "reasons": reasons,
                    "name": sm.get("personaname") or lee.get("name"),
                    "avatar": sm.get("avatarmedium"),
                    "profile": sm.get("profileurl") or f"https://steamcommunity.com/profiles/{s}",
                    "leetify": None if lee.get("_missing") or lee.get("_error") else {
                        "matches": lee.get("total_matches"), "premier": (lee.get("ranks") or {}).get("premier"),
                        "aim": (lee.get("rating") or {}).get("aim"), "preaim": ls.get("preaim"),
                        "reaction": ls.get("reaction_time_ms"), "head": ls.get("accuracy_head"),
                        "winrate": lee.get("winrate")},
                    "vac": (st.get("bans") or {}).get("NumberOfVACBans"),
                    "game_bans": (st.get("bans") or {}).get("NumberOfGameBans"),
                    "full": bool(lee and not lee.get("_missing") and not lee.get("_error")),
                    "private": bool(sm) and sm.get("communityvisibilitystate") != 3,
                    "checked_at": time.time(),
                }
                got[s] = item
                if not lee.get("_error"):   # un fallo de red no se guarda: se reintenta la próxima vez
                    db.ex("INSERT OR REPLACE INTO player_checks (steamid, data, checked_at) VALUES (?,?,?)",
                          (s, json.dumps(item), item["checked_at"]))
    return got


def roster(match_id=None, force=False):
    """Jugadores de una partida (la indicada, o la última con demo analizada) con su índice."""
    if match_id is None:
        r = db.q1("SELECT match_id FROM match_players GROUP BY match_id ORDER BY match_id DESC LIMIT 1")
        if not r:
            return {"match": None, "players": []}
        match_id = r["match_id"]
    m = db.q1("SELECT id, map, played_at, my_score, enemy_score, result, status FROM matches WHERE id=?", (match_id,))
    ps = db.q("SELECT steamid, name, is_me, my_team, kills, deaths, assists, adr, rating, premier "
              "FROM match_players WHERE match_id=? ORDER BY my_team DESC, rating DESC", (match_id,))
    res = check([p["steamid"] for p in ps if not p["is_me"]], force=force)
    for p in ps:
        p["check"] = None if p["is_me"] else res.get(str(p["steamid"]))
    return {"match": m, "players": ps}


def _steam_window(m):
    """(primer trozo de la partida, desde cuándo cuenta lo que apunta Steam) para la partida m."""
    from datetime import datetime
    ts = lambda s: datetime.fromisoformat(s).timestamp()
    # Si la app se reinició a mitad de partida, el registro en vivo la parte en dos: la anterior queda
    # «incompleta» (mismo mapa) y acaba segundos antes de que empiece esta. Se toma el inicio del primer trozo
    # (5 dic 2026: la 571 acabó a las 04:32:58 y la 572 empezó a las 04:33:15, y salían 0 jugadores).
    first, cur = m["played_at"], m
    while True:
        prev = db.q1("SELECT id, map, status, played_at, ended_at FROM matches WHERE id<? AND source='gsi' "
                     "ORDER BY id DESC LIMIT 1", (cur["id"],))
        if not (prev and prev["status"] == "incomplete" and prev["map"] == m["map"] and prev["ended_at"]
                and 0 <= ts(cur["played_at"]) - ts(prev["ended_at"]) < 300):
            break
        first, cur = prev["played_at"], prev
    start = ts(first) - 600                     # el calentamiento
    done = db.q1("SELECT MAX(ended_at) e FROM matches WHERE id<? AND status='finished'", (cur["id"],))
    if done and done["e"]:
        try:
            start = max(start, ts(done["e"]) + 30)   # nunca jugadores de la partida anterior
        except ValueError:
            pass
    return cur, start


def _keep_steam(m, cur, start, cp):
    """Añade a steam_seen_<partida> lo nuevo de una lectura de Steam. Nunca quita a nadie."""
    from datetime import datetime
    key = f"steam_seen_{cur['id']}"
    try:
        kept = json.loads(db.get_setting(key) or "{}")
    except ValueError:
        kept = {}
    if cp.get("ok"):
        me = {str(m["my_steamid"] or ""), str(cp.get("me") or "")}
        end = time.time() if m["status"] == "live" else             datetime.fromisoformat(m["ended_at"] or m["played_at"]).timestamp() + 120
        new = {p["steamid"]: p["t"] for p in cp["players"] if start <= p["t"] <= end and p["steamid"] not in me}
        if any(sid not in kept for sid in new):
            for sid, t in new.items():
                kept.setdefault(sid, t)
            db.set_setting(key, json.dumps(kept))
    return kept


def _prev_players(cur):
    """(jugadores de tu partida anterior, hora desde la que Steam ya apunta la nueva).

    Steam vuelve a apuntar a los de la partida anterior al acabar esta, a veces minutos antes de que empiece la
    siguiente (5 dic 2026: los 7 de la 574 con hora 07:05:58 y la 575 empezando a las 07:10:54; salían 14).
    Quien jugó también la anterior solo cuenta si Steam lo apuntó de nuevo al empezar la nueva (un amigo
    con el que vas en grupo)."""
    from datetime import datetime
    t0 = datetime.fromisoformat(cur["played_at"]).timestamp() - 60
    p = db.q1("SELECT id FROM matches WHERE id<? AND status='finished' AND source!='csstats' "
              "ORDER BY id DESC LIMIT 1", (cur["id"],))
    if not p:
        return set(), t0
    ids = {str(r["steamid"]) for r in db.q("SELECT steamid FROM match_players WHERE match_id=?", (p["id"],))}
    try:
        ids |= set(json.loads(db.get_setting(f"steam_seen_{p['id']}") or "{}"))
    except ValueError:
        pass
    return ids, t0


def remember_steam(match_id, data):
    """Guarda una lectura de Steam en la partida (la usa la lectura de cada segundo de coplay.start_burst)."""
    m = db.q1("SELECT id, map, played_at, ended_at, status, my_steamid FROM matches WHERE id=?", (match_id,))
    if m and m["played_at"]:
        cur, start = _steam_window(m)
        _keep_steam(m, cur, start, data)


def live_roster(match_id, force=False):
    """Jugadores de la partida en curso según la lista de «jugadores recientes» de Steam (ver coplay.py).

    Cuenta a quien Steam apuntó desde 10 min antes de que empezara la partida (el calentamiento) y nunca
    antes de que acabara la anterior. Los equipos no se saben hasta que llega la demo."""
    from . import coplay
    m = db.q1("SELECT id, map, played_at, ended_at, my_score, enemy_score, my_steamid, my_name, kills, deaths, assists, "
              "status FROM matches WHERE id=?",
              (match_id,))
    if not m or not m["played_at"]:
        return {"match": m, "players": [], "error": "No hay partida"}
    cur, start = _steam_window(m)
    # Lo que Steam ya dio para esta partida se guarda y no se quita: si una lectura posterior falla o ya no
    # los trae, siguen en la lista (antes, «Volver a comprobar» podía dejar la pestaña sin rivales).
    # Los 3 primeros minutos se lee cada segundo (coplay.start_burst); entonces no hace falta otra lectura
    cp = coplay._cache["data"] if coplay.bursting(cur["id"]) or coplay.bursting(m["id"]) else None
    cp = cp or coplay.recent(force=force)
    kept = _keep_steam(m, cur, start, cp)
    me = {str(m["my_steamid"] or ""), str(cp.get("me") or "")}
    prev, t0 = _prev_players(cur)
    seen = [{"steamid": sid, "t": t} for sid, t in sorted(kept.items(), key=lambda x: x[1])
            if sid not in me and not (sid in prev and t < t0)]
    ids = [p["steamid"] for p in seen]
    # + los que has mirado por GSI (muerto o de espectador) en esta partida o en sus trozos anteriores:
    # Steam no siempre apunta a tus compañeros, y así además se sabe quién es de tu equipo
    from . import gsi
    obs = {}
    for mid in range(cur["id"], m["id"] + 1):
        obs.update(gsi.seen_players(mid))
    ids += [s for s in obs if s not in ids and s not in me]
    res = check(ids, force=force)
    players = [{"steamid": s, "name": (res.get(s) or {}).get("name") or (obs.get(s) or {}).get("name"), "is_me": 0,
                "my_team": (obs.get(s) or {}).get("mate"), "kills": None, "premier": None, "check": res.get(s),
                "via": ("steam" if s in [p["steamid"] for p in seen] else "") + ("+gsi" if s in obs else "")} for s in ids]
    players.insert(0, {"steamid": m["my_steamid"], "name": m["my_name"], "is_me": 1, "my_team": 1, "kills": m["kills"],
                       "deaths": m["deaths"], "assists": m["assists"], "premier": None, "check": None, "via": ""})
    out = {"match": m, "players": players, "live": True,
           "burst": coplay.bursting(cur["id"]) or coplay.bursting(m["id"])}   # la página refresca más a menudo
    if not cp.get("ok"):
        out["warn"] = "Steam no respondió ahora; se muestran los que ya tenía apuntados"
    return out


def recent_matches(n=10):
    """Tus últimas partidas jugadas (en curso o acabadas) para elegir en la tarjeta Jugadores."""
    return db.q("""SELECT m.id, m.map, m.mode, m.played_at, m.my_score, m.enemy_score, m.result, m.status,
                          EXISTS(SELECT 1 FROM match_players p WHERE p.match_id=m.id) AS has_players
                   FROM matches m WHERE m.status IN ('live', 'finished') AND m.source != 'csstats'
                   ORDER BY m.played_at DESC, m.id DESC LIMIT ?""", (n,))


def latest(force=False, match_id=None):
    """Tu partida más reciente (o la indicada), en curso o acabada, con o sin demo.

    Con la demo analizada: los 9 exactos con sus equipos. Sin ella: los de tu Steam («jugadores recientes»)
    más los compañeros que la cámara siguió al morir, igual que en la tarjeta EN VIVO."""
    if match_id:
        m = db.q1("SELECT id, status FROM matches WHERE id=?", (match_id,))
    else:
        r = recent_matches(1)
        m = r[0] if r else None
    if not m:
        return {"match": None, "players": []}
    if db.q1("SELECT 1 FROM match_players WHERE match_id=? LIMIT 1", (m["id"],)):
        return roster(m["id"], force=force)
    return live_roster(m["id"], force=force)
