"""Receptor de Game State Integration: registra tus partidas en vivo."""
import threading
import time
from datetime import datetime

from . import db

_lock = threading.Lock()
_state = {"match_id": None}
live = {"connected_at": None, "last": None, "payload": None,
        "me": None,          # tus últimos datos propios (no los del compañero al que observas)
        "watching": None}    # nombre del jugador que estás observando, si no eres tú


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _new_match(m, mode, steamid, name):
    # Cualquier partida "live" anterior que no llegó a gameover queda incompleta
    db.ex("UPDATE matches SET status='incomplete' WHERE status='live' AND source='gsi'")
    mid = db.insert("matches", {
        "source": "gsi", "status": "live", "map": m.get("name"), "mode": mode,
        "played_at": _now(), "ended_at": _now(), "my_steamid": steamid, "my_name": name,
        "hs_kills": 0,
    })
    _state.clear()
    _state.update({
        "match_id": mid, "map": m.get("name"), "mode": mode, "team": None,
        "rounds_done": 0, "round": None, "deaths_round_start": 0, "deaths": 0,
        "finished": False,
        # seguimiento espacial en vivo
        "prev_kills": None, "prev_deaths": None, "prev_rhs": 0,
        "last_pos": None, "pos_saved": None, "pos_saved_t": 0, "ammo": None,
        # dinero del juego
        "prev_money": None, "money_team": None, "earned": 0, "spent": 0,
    })
    _burst(mid, 180)
    return mid


def _burst(mid, seconds):
    """Los primeros minutos de la partida se lee la lista de Steam cada segundo (ver coplay.start_burst)."""
    if seconds < 5:
        return
    try:
        from . import coplay
        coplay.start_burst(mid, int(seconds))
    except Exception as e:
        print("[gsi] coplay:", e)


def _resume(m, mode, steamid, played):
    """Tras reiniciar la app a mitad de partida, retoma la partida que estaba «live» en vez de crear otra.

    Antes se cerraba como «incompleta» y empezaba una nueva (5 dic 2026: Cache quedó partida en la 571 y
    la 572). Se retoma si es tu cuenta, el mismo mapa y modo, no ha bajado el número de rondas y la app
    recibió datos de ella hace menos de 10 minutos."""
    row = db.q1("SELECT * FROM matches WHERE status='live' AND source='gsi' ORDER BY id DESC LIMIT 1")
    if not row or row["map"] != m.get("name") or row["mode"] != mode or str(row["my_steamid"] or "") != steamid:
        return False
    try:
        idle = (datetime.now() - datetime.fromisoformat(row["ended_at"] or row["played_at"])).total_seconds()
    except (TypeError, ValueError):
        return False
    if idle > 600 or played < (row["rounds"] or 0):
        return False
    _state.clear()
    _state.update({
        "match_id": row["id"], "map": row["map"], "mode": mode, "team": None,
        "rounds_done": played, "round": None, "deaths_round_start": row["deaths"] or 0, "deaths": row["deaths"] or 0,
        "finished": False,
        "prev_kills": None, "prev_deaths": None, "prev_rhs": 0,
        "last_pos": None, "pos_saved": None, "pos_saved_t": 0, "ammo": None,
        # el dinero sigue sumando sobre lo ya apuntado; la primera lectura solo fija el punto de partida
        "prev_money": None, "money_team": None, "earned": row["money_earned"] or 0, "spent": row["money_spent"] or 0,
    })
    print(f"[GSI] partida {row['id']} retomada tras reiniciar la app ({idle:.0f} s sin datos)")
    try:   # si aún no han pasado 3 minutos desde que empezó, se sigue leyendo Steam cada segundo lo que falte
        _burst(row["id"], 180 - (datetime.now() - datetime.fromisoformat(row["played_at"])).total_seconds())
    except (TypeError, ValueError):
        pass
    return True


START_MONEY = 800       # inicio de partida y de la segunda mitad
OT_MONEY = 12500        # inicio de cada prórroga en CS2


def _track_money(player, phase, played):
    """Bajadas de dinero = compras (gastado); subidas = recompensas (ganado).

    Se ignoran los reinicios: calentamiento, descanso/cambio de lado y prórroga.
    """
    st = player.get("state") or {}
    money = st.get("money")
    team = player.get("team")
    if money is None:
        return
    prev = _state["prev_money"]
    side_change = _state["money_team"] is not None and team != _state["money_team"]
    reset = (side_change                                    # descanso / cambio de lado
             or (played == 0 and money == START_MONEY)      # del calentamiento a la ronda 1
             or (played >= 24 and money == OT_MONEY))       # empieza una prórroga
    if prev is not None and phase == "live" and not reset:
        if money < prev:
            _state["spent"] += prev - money
        elif money > prev:
            _state["earned"] += money - prev
    _state["prev_money"] = money
    _state["money_team"] = team


def _pos(s):
    """'x, y, z' -> (x, y, z)"""
    try:
        x, y, z = (float(v) for v in str(s).split(","))
        return x, y, z
    except (ValueError, TypeError):
        return None


def _event(mid, type_, pos=None, **kw):
    x, y, z = pos if pos else (None, None, None)
    db.insert("gsi_events", {"match_id": mid, "ts": time.time(), "type": type_, "x": x, "y": y, "z": z,
                             "weapon": kw.get("weapon"), "hs": kw.get("hs"), "round": _state["rounds_done"] + 1,
                             "side": _state.get("team"), "n": kw.get("n")})


def _active_weapon(player):
    for w in (player.get("weapons") or {}).values():
        if w.get("state") == "active":
            return w
    return {}


def _track(mid, player, phase):
    """Posición, kills, muertes y disparos de tu jugador mientras juegas."""
    st = player.get("state") or {}
    ms = player.get("match_stats") or {}
    pos = _pos(player.get("position"))
    alive = (st.get("health") or 0) > 0
    w = _active_weapon(player)
    wname = str(w.get("name") or "").replace("weapon_", "")
    kills, deaths = ms.get("kills", 0) or 0, ms.get("deaths", 0) or 0
    rhs = st.get("round_killhs", 0) or 0

    if _state["prev_kills"] is None:  # primera vez (o la app se reinició a mitad de partida)
        _state.update(prev_kills=kills, prev_deaths=deaths, prev_rhs=rhs)
    if rhs < _state["prev_rhs"]:
        _state["prev_rhs"] = 0  # ronda nueva

    if phase == "live":
        new_kills = kills - _state["prev_kills"]
        if new_kills > 0:
            new_hs = max(0, rhs - _state["prev_rhs"])
            kpos = pos if alive and pos else _state["last_pos"]
            for i in range(new_kills):
                _event(mid, "kill", kpos, weapon=wname, hs=1 if i < new_hs else 0)
        if deaths > _state["prev_deaths"]:
            _event(mid, "death", pos if pos and not alive else _state["last_pos"], weapon=None)
        # Disparos: la munición del arma activa baja
        a = _state["ammo"]
        clip = w.get("ammo_clip")
        if a and clip is not None and a[0] == wname and clip < a[1]:
            _event(mid, "shots", None, weapon=wname, n=a[1] - clip)
        _state["ammo"] = (wname, clip) if clip is not None else None
        # Rastro de posición: cada 48 unidades o cada 3 s
        if alive and pos:
            ps, now = _state["pos_saved"], time.time()
            if not ps or (pos[0] - ps[0]) ** 2 + (pos[1] - ps[1]) ** 2 > 48 ** 2 or now - _state["pos_saved_t"] > 3:
                _event(mid, "pos", pos)
                _state.update(pos_saved=pos, pos_saved_t=now)
    _state.update(prev_kills=kills, prev_deaths=deaths, prev_rhs=rhs)
    if alive and pos:
        _state["last_pos"] = pos


def _open_round(num):
    _state["round"] = {"num": num, "kills": 0, "hs": 0, "dmg": None, "died": 0}
    _state["deaths_round_start"] = _state.get("deaths", 0)


def _save_round(r, winner, my_side):
    won = None
    if winner and my_side:
        won = 1 if winner == my_side else 0
    db.insert("rounds", {
        "match_id": _state["match_id"], "num": r["num"], "my_side": my_side,
        "winner_side": winner, "won": won, "kills": r["kills"], "hs": r["hs"],
        "damage": r["dmg"], "died": r["died"], "reason": None,
    }, replace=True)
    agg = db.q1("SELECT SUM(hs) hs, SUM(damage) dmg, COUNT(damage) nd FROM rounds WHERE match_id=?",
                (_state["match_id"],))
    db.update("matches", {"hs_kills": agg["hs"] or 0,
                          "damage": agg["dmg"] if agg["nd"] else None},
              "id=?", (_state["match_id"],))


_ignore = {"until": 0.0}


def ignore_until(t):
    """Mientras se graba un clip 3D, CS2 reproduce tu demo y manda datos en vivo: no son una partida."""
    _ignore["until"] = max(_ignore["until"], t)


def handle(payload):
    import time
    if time.time() < _ignore["until"]:
        return
    live["last"] = _now()
    live["payload"] = payload
    if not live["connected_at"]:
        live["connected_at"] = live["last"]
    with _lock:
        try:
            _handle(payload)
        except Exception as e:  # nunca romper el receptor
            print("[GSI] error:", e)


def _handle(p):
    provider = p.get("provider") or {}
    me = str(provider.get("steamid") or "")
    excluded = {x.strip() for x in db.get_setting("excluded_steamids", "").split(",") if x.strip()}
    if me in excluded:
        return  # cuenta eliminada de la app: no se registra
    if me and not me.startswith("765611900000"):  # el simulador no cuenta como tu cuenta
        if db.get_setting("gsi_steamid") != me:
            # Has entrado en CS2 con otra cuenta: la app pasa a enseñar esa (luego puedes cambiarla a mano)
            db.set_setting("gsi_steamid", me)
            db.set_setting(db.ACTIVE_KEY, me)
    m = p.get("map")
    if not m:
        return  # en el menú
    mode = m.get("mode")
    phase = m.get("phase")
    ct = (m.get("team_ct") or {}).get("score", 0)
    t = (m.get("team_t") or {}).get("score", 0)
    played = ct + t

    cur = _state.get("match_id")
    need_new = (
        cur is None
        or _state.get("map") != m.get("name")
        or _state.get("mode") != mode
        or played < _state.get("rounds_done", 0)
        or (_state.get("finished") and phase != "gameover")
    )
    if phase == "gameover" and (cur is None or _state.get("finished")):
        return  # ya cerrada / entramos tarde a la pantalla final
    player = p.get("player") or {}
    is_me = bool(me) and str(player.get("steamid")) == me
    # Muerto o de espectador, CS2 manda los datos del compañero al que miras: no cuentan para ti
    if is_me:
        live["me"] = {"name": player.get("name"), "state": dict(player.get("state") or {}),
                      "activity": player.get("activity"), "team": player.get("team"),
                      "weapons": dict(player.get("weapons") or {})}
        live["watching"] = None
    elif player:
        live["watching"] = player.get("name")
    if need_new:
        # Solo se crea partida si eres tú quien juega (al ver una demo o de espectador
        # CS2 también envía datos, pero del jugador observado)
        if not is_me:
            return
        if not (cur is None and _resume(m, mode, me, played)):
            _new_match(m, mode, me, player.get("name") if is_me else None)
        _state["rounds_done"] = played
        _open_round(played + 1)

    mid = _state["match_id"]
    upd = {"ended_at": _now()}
    if not is_me and player.get("steamid"):
        _seen(mid, player)

    if is_me:
        if player.get("team") in ("CT", "T"):
            _state["team"] = player["team"]
        upd["my_name"] = player.get("name")
        ms = player.get("match_stats") or {}
        _state["deaths"] = ms.get("deaths", 0)
        upd.update({k: ms.get(k, 0) for k in ("kills", "deaths", "assists", "mvps", "score")})
        st = player.get("state") or {}
        r = _state["round"]
        if r and phase == "live":
            r["kills"] = max(r["kills"], st.get("round_kills", 0) or 0)
            r["hs"] = max(r["hs"], st.get("round_killhs", 0) or 0)
            if "round_totaldmg" in st:
                r["dmg"] = max(r["dmg"] or 0, st.get("round_totaldmg") or 0)
            if _state["deaths"] > _state["deaths_round_start"]:
                r["died"] = 1
        _track(mid, player, phase)
        _track_money(player, phase, played)
        upd.update(money_earned=_state["earned"], money_spent=_state["spent"])

    team = _state.get("team")
    if team:
        upd["my_score"], upd["enemy_score"] = (ct, t) if team == "CT" else (t, ct)
    upd["rounds"] = played

    # ¿Se completó una ronda?
    rnd = p.get("round") or {}
    if played > _state["rounds_done"] and phase in ("live", "intermission", "gameover"):
        r = _state["round"] or {"num": played, "kills": 0, "hs": 0, "dmg": None, "died": 0}
        r["num"] = played
        _save_round(r, rnd.get("win_team"), team)
        _state["rounds_done"] = played
        _state["round_saved"] = r
        _state["round"] = None
    elif _state["round"] is None and rnd.get("phase") in ("freezetime", "live") and phase == "live":
        _open_round(played + 1)
    elif _state["round"] is None and is_me and rnd.get("phase") == "over":
        # kills post-ronda: actualiza la ronda recién guardada
        st = player.get("state") or {}
        r = _state.get("round_saved")
        if r and (st.get("round_kills") or 0) > r["kills"]:
            r["kills"] = st["round_kills"]
            r["hs"] = max(r["hs"], st.get("round_killhs") or 0)
            _save_round(r, rnd.get("win_team"), team)

    just_finished = False
    if phase == "gameover":
        upd["status"] = "finished"
        if team:
            a, b = upd["my_score"], upd["enemy_score"]
            upd["result"] = "W" if a > b else "L" if a < b else "T"
        just_finished = not _state.get("finished")
        _state["finished"] = True

    db.update("matches", upd, "id=?", (mid,))
    if just_finished:   # aviso de descanso si llevas una mala racha (se comprueba al acabar cada partida)
        try:
            from . import analysis
            analysis.tilt_check_async()
            from . import logros
            logros.check_async()
        except Exception as e:
            print("[tilt]", e)


def _seen(mid, player):
    """Jugadores a los que miras (muerto o de espectador): CS2 manda su SteamID, nombre y equipo.

    Completa la lista de «jugadores recientes» de Steam, que no siempre apunta a tus compañeros (5 dic 2026:
    faltaban 2 de 4 compañeros en una partida y 1 de 4 en otra; los rivales salían todos)."""
    sid = str(player["steamid"])
    key = f"gsi_seen_{mid}"
    seen = _state.setdefault("seen", None)
    if seen is None:
        import json
        try:
            seen = json.loads(db.get_setting(key) or "{}")
        except ValueError:
            seen = {}
        _state["seen"] = seen
    mate = 1 if player.get("team") and player.get("team") == _state.get("team") else 0
    if sid in seen and seen[sid].get("mate") == mate:
        return
    import json
    seen[sid] = {"name": player.get("name"), "mate": mate}
    db.set_setting(key, json.dumps(seen))


def seen_players(mid):
    """{steamid: {"name", "mate"}} de los jugadores que has observado en esa partida."""
    import json
    try:
        return json.loads(db.get_setting(f"gsi_seen_{mid}") or "{}")
    except ValueError:
        return {}


def live_status():
    mid = _state.get("match_id")
    m = db.q1("SELECT * FROM matches WHERE id=?", (mid,)) if mid else None
    p = live.get("payload") or {}
    pl = p.get("player") or {}
    here = None
    pos = _pos(pl.get("position")) if pl else None
    if m and pos and str(pl.get("steamid")) == str((p.get("provider") or {}).get("steamid")):
        from . import radar
        ov = radar.overview(m["map"])
        if ov:
            x, y = radar.to_pixel(ov, pos[0], pos[1])
            lz = ov.get("lower_max_z")
            here = {"x": round(x, 1), "y": round(y, 1), "l": "lower" if lz is not None and pos[2] < lz else "",
                    "side": pl.get("team")}
    eco = None
    if m and m["status"] == "live":
        try:   # qué te conviene comprar (cs2stats/economia.py): tu dinero, el marcador y el bonus por derrota
            from . import economia
            eco = economia.advice(p, live.get("me"), db.q("SELECT num, won FROM rounds WHERE match_id=?", (m["id"],)))
        except Exception as e:
            print("[economia]", e)
    me = dict(live.get("me") or {})
    me.pop("weapons", None)
    return {
        "eco": eco,
        "last_update": live["last"],
        "in_match": bool(m and m["status"] == "live"),
        "match": m,
        "player": me or None,              # siempre tus datos, aunque estés observando a otro
        "watching": live.get("watching"),  # a quién observas ahora (si no eres tú)
        "here": here,
        "map_phase": (p.get("map") or {}).get("phase"),
    }
