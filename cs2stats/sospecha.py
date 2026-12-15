"""Índice de sospecha de trampas de los jugadores de una partida (0 = limpio, 100 = baneado).

Fuentes (solo lectura de datos públicos, nada toca CS2):
- Steam Web API con tu clave: baneos VAC / de juego (GetPlayerBans) y perfil (GetPlayerSummaries:
  antigüedad de la cuenta, perfil privado, avatar y nombre).
- API pública de Leetify (sin clave): baneos que conoce, puntería, preaim, tiempo de reacción y
  % de disparos a la cabeza. Solo tiene datos de quien se ha registrado en Leetify.

El porcentaje NO es una prueba: un baneo es un hecho (100 %); el resto son señales que suman.
Las referencias se miden con profesionales (s1mple: preaim 7,2°, reacción 447 ms, cabeza 31,7 %),
así que un jugador muy bueno pero legal queda por debajo de los umbrales. Cuando ya hay bastantes perfiles
de Leetify guardados de jugadores de su nivel (Premier ±2.500), se mira además en qué lugar queda entre
ellos; y si su preaim o su reacción mejoran de golpe entre dos consultas, también cuenta.

Señales de tus demos (solo de las partidas que tienes): tiempo hasta el daño y mira al aparecer el rival
comparados con todos los jugadores de tus demos, impactos a rivales que no tenía a la vista comparados
con los otros 9 de esa misma partida (depende mucho del mapa: en Dust2 es normal un 40 %) y bajas a
través de humo o de pared. Cada señal lleva botones a esos momentos en la repetición 2D. Los umbrales de
Leetify nunca se aplican a estas medidas: se miden de otra forma.
"""
import json
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import db

UA = {"User-Agent": "cs2stats-local"}
STEAM = "https://api.steampowered.com/ISteamUser/{}/?key={}&steamids={}"
TTL = 12 * 3600          # cada perfil se vuelve a consultar como mucho cada 12 h
_lock = threading.Lock()


_tables = []


def _ensure_table():
    if _tables:
        return
    db.ex("CREATE TABLE IF NOT EXISTS player_checks (steamid TEXT PRIMARY KEY, data TEXT, checked_at REAL)")
    # Perfiles públicos de Leetify tal cual (el último) y un resumen por día para ver cambios bruscos
    db.ex("CREATE TABLE IF NOT EXISTS leetify_profiles (steamid TEXT PRIMARY KEY, data TEXT, fetched_at REAL)")
    db.ex("""CREATE TABLE IF NOT EXISTS leetify_history (steamid TEXT, day TEXT, matches INTEGER, premier INTEGER,
             aim REAL, preaim REAL, reaction REAL, head REAL, PRIMARY KEY (steamid, day))""")
    _tables.append(1)


def _store_leetify(sid, lee):
    from datetime import date
    keep = dict(lee)
    keep["recent_matches"] = (lee.get("recent_matches") or [])[:20]
    st, rt = lee.get("stats") or {}, lee.get("rating") or {}
    db.ex("INSERT OR REPLACE INTO leetify_profiles (steamid, data, fetched_at) VALUES (?,?,?)",
          (sid, json.dumps(keep, separators=(",", ":")), time.time()))
    db.ex("INSERT OR REPLACE INTO leetify_history (steamid, day, matches, premier, aim, preaim, reaction, head) "
          "VALUES (?,?,?,?,?,?,?,?)", (sid, date.today().isoformat(), lee.get("total_matches"),
                                      (lee.get("ranks") or {}).get("premier"), rt.get("aim"), st.get("preaim"),
                                      st.get("reaction_time_ms"), st.get("accuracy_head")))


BAND = 2500              # «su nivel»: Premier ±2.500
BAND_MIN = 60            # perfiles de su nivel necesarios para compararlo con ellos


def _band_ref(premier):
    """Preaim, reacción y cabeza (último dato) de los jugadores de nivel parecido que has comprobado."""
    if not premier:
        return None
    rows = db.q_all("""SELECT h.preaim, h.reaction, h.head FROM leetify_history h
                       JOIN (SELECT steamid, MAX(day) d FROM leetify_history GROUP BY steamid) x
                       ON h.steamid = x.steamid AND h.day = x.d
                       WHERE h.premier BETWEEN ? AND ? AND h.matches >= 10""", (premier - BAND, premier + BAND))
    return rows if len(rows) >= BAND_MIN else None


def _jump(sid, lee):
    """Mejora brusca entre consultas (cuenta comprada, o empezó a usar algo): (puntos, motivo) o None."""
    from datetime import date, timedelta
    old = db.q_all("""SELECT day, preaim, reaction, aim FROM leetify_history WHERE steamid=? AND day >= ?
                      ORDER BY day LIMIT 1""", (sid, (date.today() - timedelta(days=60)).isoformat()))
    st, rt = lee.get("stats") or {}, lee.get("rating") or {}
    if not old or old[0]["day"] == date.today().isoformat():
        return None
    o, days = old[0], (date.today() - date.fromisoformat(old[0]["day"])).days
    if o["preaim"] and st.get("preaim") is not None and o["preaim"] - st["preaim"] >= 3:
        return 15, f"Su preaim pasó de {o['preaim']:.1f}° a {st['preaim']:.1f}° en {days} días"
    if o["reaction"] and st.get("reaction_time_ms") is not None and o["reaction"] - st["reaction_time_ms"] >= 120:
        return 15, f"Su reacción pasó de {o['reaction']:.0f} a {st['reaction_time_ms']:.0f} ms en {days} días"
    if o["aim"] and rt.get("aim") is not None and rt["aim"] - o["aim"] >= 20:
        return 10, f"Su puntería en Leetify subió de {o['aim']:.0f} a {rt['aim']:.0f} en {days} días"
    return None


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _leetify(sid):
    """Perfil de Leetify (leetify.py). Sin clave devuelve {"_error", "_nokey"}: se guarda igual (no es un fallo de red)."""
    from . import leetify
    d = leetify.profile(sid)
    if d.get("_nokey"):
        return {"_error": "sin clave", "_nokey": True}
    return d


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


def _share(v, vals, lower):
    """Parte de los jugadores de referencia que lo hacen igual o mejor que v."""
    vals = [x for x in vals if x is not None]
    return sum(1 for x in vals if (x <= v if lower else x >= v)) / len(vals) if vals else None


def score(steam, lee, ref=None, jump=None):
    """(porcentaje 0–100 o None si no hay datos, lista de motivos legibles). ref: perfiles de Leetify de jugadores
    de su nivel (ver _band_ref); jump: mejora brusca entre consultas (ver _jump)."""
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
            # Frente a los jugadores de su nivel que has comprobado: suma lo que falte hasta su puesto
            if ref:
                for key, val, lower, txt in (("preaim", pre, True, "Preaim de {:.1f}°"), ("reaction", react, True, "Reacción de {:.0f} ms"),
                                             ("head", head, False, "{:.0f} % a la cabeza")):
                    if val is None:
                        continue
                    sh = _share(val, [r[key] for r in ref], lower)
                    if sh is not None and sh <= 0.02:
                        extra = 12 if sh <= 0.005 else 5
                        pts += extra
                        reasons.append((txt.format(val) + f": {'mejor' if lower else 'más'} que el {100 * (1 - sh):.1f} % de los "
                                        f"{len(ref)} jugadores de su nivel que has comprobado").replace(".", ","))
            if jump:
                pts += jump[0]; reasons.append(jump[1])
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
                ok_lee = bool(lee) and not lee.get("_missing") and not lee.get("_error")
                ref = jump = None
                if ok_lee:
                    try:
                        ref = _band_ref((lee.get("ranks") or {}).get("premier"))
                        jump = _jump(s, lee)
                        _store_leetify(s, lee)
                    except Exception as e:
                        print("[sospecha] leetify guardado", e)
                pct, reasons = score(st, lee, ref, jump)
                if not has_key:
                    reasons.append("Sin clave de la Steam Web API: no se comprueban los baneos de Steam")
                if lee.get("_nokey"):
                    reasons.append("Sin clave de Leetify: no se miran su preaim, reacción ni cabeza (Configuración → Leetify)")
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
                if not lee.get("_error") or lee.get("_nokey"):   # un fallo de red no se guarda: se reintenta la próxima vez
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
    try:
        sig = demo_signals(match_id)
    except Exception as e:
        print("[sospecha] señales de la demo", e)
        sig = {}
    for p in ps:
        c = None if p["is_me"] else res.get(str(p["steamid"]))
        d = sig.get(str(p["steamid"]))
        if d and not p["is_me"]:
            p["demo"] = d
            if d["pts"] and (c is None or (c.get("pct") or 0) < 100):
                c = dict(c or {"reasons": [], "full": False})
                c["pct"] = min(99, (c.get("pct") or 0) + d["pts"])
                c["reasons"] = [r for r in c.get("reasons") or [] if r not in ("Nada sospechoso", "Sin datos")] + d["signals"]
        p["check"] = c
    return {"match": m, "players": ps}


# ---------------------------------------------------------------- señales de tus demos
_pool_cache = {}


def _demo_pool():
    """Una fila por jugador y partida con demo (medidas de la versión 5 de la puntería en adelante)."""
    k = db.q_all("SELECT COUNT(*) n, MAX(match_id) m, SUM(version) v FROM match_spatial")[0]
    key = (k["n"], k["m"], k["v"])
    if _pool_cache.get("key") == key:
        return _pool_cache["rows"]
    rows = db.with_spatial(db.q_all("""SELECT m.id, s.version AS sver FROM matches m JOIN match_spatial s
                                       ON s.match_id = m.id WHERE s.version >= 5"""), source=None)
    out = []
    for r in rows:
        d = r["data"]
        nk, smk, wb = defaultdict(int), defaultdict(int), defaultdict(int)
        for kk in d.get("kills") or []:
            a = kk.get("a")
            if a and a != kk.get("v") and not kk.get("tk"):
                nk[a] += 1
                smk[a] += bool(kk.get("smk"))
                wb[a] += bool(kk.get("wb"))
        for sid, a in (d.get("aim") or {}).items():
            n = a.get("n") or {}
            out.append({"match": r["id"], "sid": sid, "ttd": a.get("ttd"), "n_ttd": n.get("ttd", 0),
                        "xhair": a.get("xhair"), "n_xhair": n.get("xhair", 0), "unseen": a.get("unseen"),
                        "n_unseen": n.get("unseen", 0), "unseen_t": a.get("unseen_t") or [],
                        "ttd_t": a.get("ttd_t") or [], "xhair_t": a.get("xhair_t") or [],
                        "kills": nk[sid], "smk": smk[sid], "wb": wb[sid]})
    _pool_cache.update(key=key, rows=out)
    return out


def _unseen_z(r, others):
    """(z, % del resto de la partida, nº de rivales sin ver) de un jugador frente a los otros de su partida."""
    import math
    others = [x for x in others if x["sid"] != r["sid"] and x["unseen"] is not None and x["n_unseen"]]
    if r["unseen"] is None or not others:
        return None
    k = round(r["unseen"] * r["n_unseen"] / 100)
    no = sum(x["n_unseen"] for x in others)
    p0 = sum(round(x["unseen"] * x["n_unseen"] / 100) for x in others) / no
    if not 0 < p0 < 1:
        return None
    return (k - r["n_unseen"] * p0) / math.sqrt(r["n_unseen"] * p0 * (1 - p0)), p0, k


def _dispersion(pool):
    """Cuánto más varía de verdad «sin ver» entre jugadores que si cada caso fuera independiente (z² medio)."""
    by = defaultdict(list)
    for r in pool:
        by[r["match"]].append(r)
    zs = [z[0] for rs in by.values() for r in rs if r["n_unseen"] >= 8 for z in [_unseen_z(r, rs)] if z]
    return max(1.0, sum(z * z for z in zs) / len(zs)) if len(zs) >= 30 else 2.0


def demo_signals(match_id):
    """{steamid: {"pts", "signals": [motivos], "values": {...}, "chips": [{"r", "t", "k"}]}} de una partida con demo.
    Cada señal se mide contra lo que hacen los jugadores de tus demos y pide muestra suficiente: con 34 partidas
    salta en ~3 de cada 100 jugadores (señal fuerte en ~1 de cada 100)."""
    import math
    pool = _demo_pool()
    here = [r for r in pool if r["match"] == match_id]
    if not here:
        return {}
    if "phi" not in _pool_cache or _pool_cache.get("phi_key") != _pool_cache.get("key"):
        _pool_cache["phi"], _pool_cache["phi_key"] = _dispersion(pool), _pool_cache.get("key")
    phi = _pool_cache["phi"]
    ref_ttd = [r["ttd"] for r in pool if r["ttd"] is not None and r["n_ttd"] >= 5]
    ref_xh = [r["xhair"] for r in pool if r["xhair"] is not None and r["n_xhair"] >= 5]
    med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
    data = None
    out = {}
    for r in here:
        pts, sig, chips, vals = 0, [], [], {}
        # Tiempo hasta el daño y mira: cada duelo tiene ±0,26 s de incertidumbre (la marca de «visto» cambia
        # cada medio segundo), así que hacen falta 8 duelos para contarlo y 12 para que sea una señal fuerte
        for key, ref, unit, txt in (("ttd", ref_ttd, "ms", "Tardó {v} ms en hacer daño desde que aparecía el rival"),
                                    ("xhair", ref_xh, "°", "Su mira ya estaba a {v}° del rival cuando aparecía")):
            v, n = r[key], r["n_" + key]
            if v is None or n < 5 or len(ref) < 50:
                continue
            sh = _share(v, ref, True)
            vals[key] = {"v": v, "n": n, "med": med(ref), "share": round(100 * sh, 1)}
            fv = f"{v:.0f}" if key == "ttd" else f"{v:.1f}".replace(".", ",")
            fm = f"{med(ref):.0f} ms" if key == "ttd" else f"{med(ref):.1f}°".replace(".", ",")
            if sh <= 0.01 and n >= 12:
                pts += 15
                sig.append(txt.format(v=fv) + f" ({n} duelos): mejor que el 99 % de los jugadores de tus demos (mediana {fm})")
            elif sh <= 0.02 and n >= 8:
                pts += 6
                sig.append(txt.format(v=fv) + f" ({n} duelos; mediana de tus demos {fm})")
            else:
                continue
            # Los duelos más rápidos (o con la mira más cerca), para mirarlos en la Replay
            chips += [{"r": x[0], "t": x[1], "k": (f"≤ {x[3]} ms" if len(x) >= 4 else f"{x[2]} ms") if key == "ttd"
                       else f"{x[2]}°".replace(".", ",")}
                      for x in r[key + "_t"][:4] if isinstance(x, list) and len(x) >= 3]
        # Rivales a los que dio sin verlos, frente a los otros 9 de la partida (el mapa cambia mucho lo normal),
        # con el margen corregido por lo que varía de verdad entre jugadores (phi, medido en tus demos)
        uz = _unseen_z(r, here) if r["n_unseen"] >= 10 else None
        if uz:
            z = uz[0] / math.sqrt(phi)
            vals["unseen"] = {"v": r["unseen"], "n": r["n_unseen"], "lobby": round(100 * uz[1], 1), "z": round(z, 1)}
            if z >= 2.5:
                pts += 15 if z >= 3.1 else 6
                sig.append(f"A {uz[2]} de los {r['n_unseen']} rivales a los que dio ({r['unseen']:.0f} %), el primer impacto de la ronda "
                           f"fue sin tenerlos a la vista (el resto de la partida, {100 * uz[1]:.0f} %)")
                chips += [{"r": x[0], "t": x[1], "k": "sin ver"} for x in r["unseen_t"][:6] if isinstance(x, list)]
        # Bajas a través de humo o de pared: qué parte de los jugadores de tus demos hace tantas en una partida
        for key, lab in (("smk", "a través de humo"), ("wb", "a través de pared")):
            if r[key] >= 2:
                sh = sum(1 for x in pool if x[key] >= r[key]) / len(pool)
                vals[key] = {"v": r[key], "share": round(100 * sh, 1)}
                if sh <= 0.03:
                    pts += 10 if sh <= 0.01 else 4
                    sig.append(f"{r[key]} bajas {lab} en una partida (solo el {100 * sh:.1f} % de los jugadores de tus demos hace tantas)".replace(".", ","))
                    if data is None:
                        data = db.with_spatial(db.q_all("SELECT m.id, s.version AS sver FROM matches m JOIN match_spatial s ON s.match_id = m.id WHERE m.id=?", (match_id,)), source=None)
                    for kk in (data[0]["data"].get("kills") or []) if data else []:
                        if kk.get("a") == r["sid"] and kk.get(key):
                            chips.append({"r": kk.get("r"), "t": kk.get("t"), "k": "humo" if key == "smk" else "pared"})
        if vals:
            out[r["sid"]] = {"pts": min(40, pts), "signals": sig, "values": vals, "chips": chips[:10]}
    return out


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
