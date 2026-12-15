"""Rastreador de baneos: vigila a todos los jugadores con los que has coincidido y avisa si los banean.

De dónde salen los jugadores:
- las demos (los 10, con su equipo: match_players);
- la lista de «jugadores recientes» de Steam guardada en vivo (steam_seen_<partida>) y los que viste por GSI
  (gsi_seen_<partida>), solo si la demo no trae a los 10 (si los trae, lo demás es ruido del vestíbulo).

Steam Web API (tu clave, la misma de «Jugadores»): GetPlayerBans, 100 jugadores por consulta. Da cuántos
baneos VAC y de juego tiene cada cuenta y hace cuántos días fue el último. La fecha del baneo se guarda la
primera vez que se ve (hoy − días) y no se recalcula. Un baneo con fecha igual o posterior a tu última
partida con él es «después de jugar contigo»: en esa partida probablemente hacía trampas. Uno anterior es
de otro juego o de antes (una cuenta con VAC en CS2 no puede jugar partidas con VAC).

Cuándo: al arrancar, los jugadores nuevos cada 20 min y todos cada 6 h (solo la app principal). Si un
jugador que ya se había comprobado tiene un baneo nuevo, se guarda en ban_events y llega un aviso de Windows.
"""
import json
import threading
import time
import traceback
from datetime import date, datetime, timedelta

from . import db

STEAM = "https://api.steampowered.com/ISteamUser/GetPlayerBans/v1/?key={}&steamids={}"
FULL_EVERY_H = 6
NEW_EVERY_MIN = 20
_lock = threading.Lock()
_tables = []
status = {"running": False, "last": None, "error": None, "checked": 0}


def _ensure():
    if _tables:
        return
    db.ex("""CREATE TABLE IF NOT EXISTS ban_watch (
                steamid TEXT PRIMARY KEY, vac INTEGER, game INTEGER, community INTEGER, economy TEXT,
                ban_date TEXT, first_checked TEXT, last_checked TEXT)""")
    db.ex("""CREATE TABLE IF NOT EXISTS ban_events (
                steamid TEXT, detected_at TEXT, vac_before INTEGER, vac INTEGER, game_before INTEGER, game INTEGER,
                ban_date TEXT, notified INTEGER DEFAULT 0, PRIMARY KEY (steamid, detected_at))""")
    _tables.append(1)


# ---------------------------------------------------------------- jugadores con los que has coincidido
def encounters(all_accounts=True):
    """[{steamid, name, match_id, team (1 compañero, 0 rival, None no se sabe)}] de todas tus partidas."""
    q = db.q_all if all_accounts else db.q
    out, full = [], {}
    for r in q("""SELECT mp.match_id, mp.steamid, mp.name, mp.is_me, mp.my_team FROM match_players mp
                  JOIN matches m ON m.id = mp.match_id"""):
        full[r["match_id"]] = full.get(r["match_id"], 0) + 1
        if not r["is_me"] and r["steamid"]:
            out.append({"steamid": str(r["steamid"]), "name": r["name"], "match_id": r["match_id"], "team": r["my_team"]})
    known = {(e["match_id"], e["steamid"]) for e in out}
    mine = {str(r["my_steamid"]) for r in q("SELECT DISTINCT my_steamid FROM matches WHERE my_steamid IS NOT NULL")}
    ids = {r["id"] for r in q("SELECT id FROM matches")}
    for r in db.q_all("SELECT key, value FROM settings WHERE key LIKE 'steam_seen_%' OR key LIKE 'gsi_seen_%'"):
        try:
            mid, data = int(r["key"].rsplit("_", 1)[1]), json.loads(r["value"] or "{}")
        except (ValueError, TypeError):
            continue
        if mid not in ids or full.get(mid, 0) >= 10:
            continue
        gsi = r["key"].startswith("gsi_")
        for sid, v in data.items():
            if sid in mine or (mid, sid) in known or not sid.isdigit():
                continue
            known.add((mid, sid))
            out.append({"steamid": sid, "name": (v or {}).get("name") if gsi and isinstance(v, dict) else None,
                        "match_id": mid, "team": (1 if v.get("mate") else 0) if gsi and isinstance(v, dict) else None})
    return out


# ---------------------------------------------------------------- consulta a Steam
def _fetch(ids, key):
    from .sospecha import _get
    out = {}
    for i in range(0, len(ids), 100):
        part = ids[i:i + 100]
        for p in _get(STEAM.format(key, ",".join(part)), timeout=15).get("players", []):
            out[str(p.get("SteamId"))] = p
    return out


def refresh(only_new=False, notify=True):
    """Comprueba en Steam los jugadores (solo los que no se han mirado nunca, con only_new). Devuelve un resumen."""
    _ensure()
    key = db.get_setting("steam_webapi_key")
    if not key:
        status["error"] = "Falta la clave de la Steam Web API (Configuración → Cuentas)"
        return {"ok": False, "error": status["error"]}
    if not _lock.acquire(blocking=False):
        return {"ok": False, "error": "Ya se está comprobando"}
    try:
        status.update(running=True, error=None)
        ids = sorted({e["steamid"] for e in encounters()})
        known = {r["steamid"]: r for r in db.q_all("SELECT * FROM ban_watch")}
        todo = [s for s in ids if s not in known] if only_new else ids
        if not todo:
            return {"ok": True, "checked": 0, "new": []}
        got = _fetch(todo, key)
        today, now = date.today(), datetime.now().isoformat(timespec="seconds")
        new_events = []
        with db.transaction() as c:
            for sid, p in got.items():
                vac, game = int(p.get("NumberOfVACBans") or 0), int(p.get("NumberOfGameBans") or 0)
                old = known.get(sid)
                days = p.get("DaysSinceLastBan")
                ban_date = old["ban_date"] if old else None
                more = old is not None and (vac + game) > (old["vac"] or 0) + (old["game"] or 0)
                if (vac or game) and (not ban_date or more):
                    ban_date = (today - timedelta(days=int(days or 0))).isoformat()
                c.execute("""INSERT INTO ban_watch (steamid, vac, game, community, economy, ban_date, first_checked, last_checked)
                             VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(steamid) DO UPDATE SET vac=excluded.vac,
                             game=excluded.game, community=excluded.community, economy=excluded.economy,
                             ban_date=excluded.ban_date, last_checked=excluded.last_checked""",
                          (sid, vac, game, int(bool(p.get("CommunityBanned"))), p.get("EconomyBan") or "none",
                           ban_date if (vac or game) else None, now, now))
                if more:
                    c.execute("""INSERT OR IGNORE INTO ban_events (steamid, detected_at, vac_before, vac, game_before, game,
                                 ban_date) VALUES (?,?,?,?,?,?,?)""",
                              (sid, now, old["vac"] or 0, vac, old["game"] or 0, game, ban_date))
                    new_events.append(sid)
        status["checked"] = len(got)
        _flag_matches()
        if notify:
            _notify_events()
        db.set_setting("ban_last_new", now)
        if not only_new:
            db.set_setting("ban_last_full", now)
        return {"ok": True, "checked": len(got), "new": new_events}
    except Exception as e:
        status["error"] = f"No se pudo consultar Steam: {str(e)[:120]}"
        traceback.print_exc()
        return {"ok": False, "error": status["error"]}
    finally:
        status.update(running=False, last=datetime.now().isoformat(timespec="seconds"))
        _lock.release()


def refresh_async(only_new=False):
    threading.Thread(target=refresh, kwargs={"only_new": only_new}, daemon=True, name="baneos").start()


def _after(rows):
    """{steamid: (partida más reciente con él antes del baneo, nº de partidas juntos)} de los baneados después."""
    _ensure()
    bans = {r["steamid"]: r for r in db.q_all("SELECT * FROM ban_watch WHERE (vac > 0 OR game > 0) AND ban_date IS NOT NULL")}
    out = {}
    for e in rows:
        b = bans.get(e["steamid"])
        if not b or not e.get("played_at"):
            continue
        if e["played_at"][:10] <= b["ban_date"]:
            cur = out.get(e["steamid"])
            if not cur or e["played_at"] > cur[0]["played_at"]:
                out[e["steamid"]] = (e, (cur[1] if cur else 0) + 1)
            else:
                out[e["steamid"]] = (cur[0], cur[1] + 1)
    return out, bans


def _with_dates(rows, q=db.q_all):
    when = {r["id"]: r for r in q("""SELECT id, played_at, map, mode, result, my_score, enemy_score, premier_old,
                                             premier_new, source FROM matches""")}
    out = []
    for e in rows:
        m = when.get(e["match_id"])
        if m:
            out.append({**e, **{k: m[k] for k in m if k != "id"}})
    return out


def _flag_matches():
    """Marca con «VAC» en la lista las partidas en las que jugaba alguien baneado después."""
    after, _ = _after(_with_dates(encounters()))
    ids = {e["match_id"] for e, _ in after.values()}
    for mid in ids:
        db.ex("UPDATE matches SET has_banned=1 WHERE id=? AND COALESCE(has_banned,0)=0", (mid,))


def _names():
    names = {}
    for r in db.q_all("SELECT steamid, name FROM match_players WHERE name IS NOT NULL ORDER BY match_id"):
        names[str(r["steamid"])] = r["name"]
    checks = {}
    try:
        for r in db.q_all("SELECT steamid, data FROM player_checks"):
            try:
                checks[str(r["steamid"])] = json.loads(r["data"])
            except ValueError:
                pass
    except Exception:
        pass
    return names, checks


def _notify_events():
    rows = db.q_all("SELECT * FROM ban_events WHERE notified=0")
    if not rows:
        return
    if db.get_setting("ban_notify", "1") != "1":
        db.ex("UPDATE ban_events SET notified=1 WHERE notified=0")
        return
    after, _ = _after(_with_dates(encounters()))
    names, checks = _names()
    from .utils_extra import notify
    for ev in rows:
        hit = after.get(ev["steamid"])
        if hit:
            e = hit[0]
            name = names.get(ev["steamid"]) or (checks.get(ev["steamid"]) or {}).get("name") or ev["steamid"]
            kind = "VAC" if ev["vac"] > ev["vac_before"] else "de juego"
            side = {1: "en tu equipo", 0: "contra ti"}.get(e.get("team"), "contigo")
            res = {"W": "ganaste", "L": "perdiste", "T": "empataste"}.get(e.get("result"), "")
            score = f" ({res} {e.get('my_score')}–{e.get('enemy_score')})" if res else ""
            mapa = (e.get("map") or "").replace("de_", "").capitalize()
            day = f"{e['played_at'][8:10]}/{e['played_at'][5:7]}"
            try:
                notify(f"Baneado: {name}", f"Baneo {kind}. Jugó {side} el {day} en {mapa}{score}.")
            except Exception:
                traceback.print_exc()
        db.ex("UPDATE ban_events SET notified=1 WHERE steamid=? AND detected_at=?", (ev["steamid"], ev["detected_at"]))


# ---------------------------------------------------------------- resumen para la página
def summary():
    """Baneados después de jugar contigo (con la partida), estadísticas y estado de la vigilancia."""
    _ensure()
    rows = _with_dates(encounters(all_accounts=False), q=db.q)
    players = {e["steamid"] for e in rows}
    after, bans = _after(rows)
    names, checks = _names()
    mp = {}
    for r in db.q("""SELECT match_id, steamid, kills, deaths, assists, adr, rating FROM match_players WHERE is_me=0"""):
        mp[(r["match_id"], str(r["steamid"]))] = r
    week = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
    recent = {r["steamid"]: r["detected_at"] for r in db.q_all("SELECT steamid, MAX(detected_at) detected_at FROM ban_events "
                                                                "GROUP BY steamid HAVING MAX(detected_at) >= ?", (week,))}
    def pct_before(sid, ban_date):
        """Índice de sospecha calculado antes del baneo (después ya incluye el baneo y no dice nada)."""
        ck = checks.get(sid) or {}
        t = ck.get("checked_at")
        if ck.get("pct") is None or not t or not ban_date:
            return None
        return ck["pct"] if date.fromtimestamp(t).isoformat() < ban_date else None

    items = []
    for sid, (e, n) in after.items():
        b, ck = bans[sid], checks.get(sid) or {}
        stats = mp.get((e["match_id"], sid))
        items.append({
            "steamid": sid, "name": names.get(sid) or ck.get("name") or e.get("name") or sid, "avatar": ck.get("avatar"),
            "vac": b["vac"], "game": b["game"], "ban_date": b["ban_date"],
            "days_after": (date.fromisoformat(b["ban_date"]) - date.fromisoformat(e["played_at"][:10])).days,
            "together": n, "team": e.get("team"), "pct": pct_before(sid, b["ban_date"]), "new_at": recent.get(sid),
            "match": {"id": e["match_id"], "map": e.get("map"), "played_at": e.get("played_at"), "mode": e.get("mode"),
                      "result": e.get("result"), "my_score": e.get("my_score"), "enemy_score": e.get("enemy_score"),
                      "premier_delta": (e["premier_new"] - e["premier_old"]) if e.get("premier_new") and e.get("premier_old") else None,
                      "demo": stats is not None},
            "stats": stats and {k: stats[k] for k in ("kills", "deaths", "assists", "adr", "rating")},
        })
    items.sort(key=lambda x: (x["ban_date"], x["match"]["played_at"]), reverse=True)
    # Partidas con un tramposo (baneado después) en cada equipo
    by_match = {}
    for it in items:
        by_match.setdefault(it["match"]["id"], {"m": it["match"], "rival": 0, "mate": 0, "unknown": 0})
        by_match[it["match"]["id"]][{0: "rival", 1: "mate"}.get(it["team"], "unknown")] += 1
    def rec(cond):
        ms = [x["m"] for x in by_match.values() if cond(x)]
        lost = sum(-m["premier_delta"] for m in ms if m["premier_delta"] and m["premier_delta"] < 0 and m["result"] == "L")
        return {"n": len(ms), "w": sum(m["result"] == "W" for m in ms), "l": sum(m["result"] == "L" for m in ms),
                "t": sum(m["result"] == "T" for m in ms), "premier_lost": lost}
    before = [sid for sid in players if sid in bans and sid not in after]
    last_with = {}
    for e in rows:
        if e["steamid"] in before and (e["steamid"] not in last_with or e["played_at"] > last_with[e["steamid"]]["played_at"]):
            last_with[e["steamid"]] = e
    old_items = sorted(({"steamid": sid, "name": names.get(sid) or (checks.get(sid) or {}).get("name") or sid,
                         "vac": bans[sid]["vac"], "game": bans[sid]["game"], "ban_date": bans[sid]["ban_date"],
                         "team": last_with[sid].get("team"), "match": {"id": last_with[sid]["match_id"],
                         "map": last_with[sid].get("map"), "played_at": last_with[sid].get("played_at")}}
                        for sid in before if sid in last_with), key=lambda x: x["match"]["played_at"], reverse=True)
    days = sorted(it["days_after"] for it in items)
    # ¿Acertaba el índice de sospecha? (de los que se comprobaron en «Jugadores»)
    # Los ya baneados antes no cuentan (su índice es 100 por el baneo); a los baneados después, el de antes
    checked = [(sid, pct_before(sid, bans[sid]["ban_date"]) if sid in after else (checks.get(sid) or {}).get("pct"))
               for sid in players if sid not in before]
    checked = [(s, p) for s, p in checked if p is not None]
    hi = [s for s, p in checked if p >= 50]
    lo = [s for s, p in checked if p < 50]
    watched = db.q_all("SELECT COUNT(*) n, MAX(last_checked) t FROM ban_watch")[0]
    seen = {r["steamid"] for r in db.q_all("SELECT steamid FROM ban_watch")}
    return {
        "players": len(players), "checked": len(players & seen),
        "items": items, "old": old_items, "after": len(items), "before": len(before),
        "notify": db.get_setting("ban_notify", "1") == "1",
        "rate": round(100 * len(items) / len(players), 2) if players else None,
        "vs": rec(lambda x: x["rival"] > 0), "with": rec(lambda x: x["mate"] > 0 and not x["rival"]),
        "matches": len({e["match_id"] for e in rows}),
        "median_days": days[len(days) // 2] if days else None,
        "csstats_flagged": db.q("SELECT COUNT(*) n FROM matches WHERE source LIKE 'csstats%' AND has_banned=1")[0]["n"],
        "index": {"hi": len(hi), "hi_banned": sum(1 for s in hi if s in after), "lo": len(lo),
                  "lo_banned": sum(1 for s in lo if s in after)},
        "last_full": db.get_setting("ban_last_full"), "last_check": watched["t"],
        "has_key": bool(db.get_setting("steam_webapi_key")), "status": status,
    }


# ---------------------------------------------------------------- en segundo plano
def start_background():
    def loop():
        time.sleep(90)
        while True:
            try:
                last = db.get_setting("ban_last_full")
                old = not last or datetime.now() - datetime.fromisoformat(last) > timedelta(hours=FULL_EVERY_H)
                refresh(only_new=not old)
            except Exception:
                traceback.print_exc()
            time.sleep(NEW_EVERY_MIN * 60)
    threading.Thread(target=loop, daemon=True, name="baneos").start()
