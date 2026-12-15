"""Resumen del año (tipo «Wrapped»): tu año en CS2 en diapositivas y en una tarjeta PNG para compartir.

Junta lo que ya sabe la app de ese año: partidas, horas, victorias, tus números, Premier (inicio, final y
máximo), mapas, armas, calendario (mes, día de la semana y hora), rachas, compañeros, tu «némesis», la mejor
partida y la mejor jugada (Buscador de jugadas, con botón a la Replay), XP ganada, inventario, FACEIT y
jugadores baneados después de jugar contigo. Si el año anterior tiene partidas, se compara con él.
"""
from collections import Counter, defaultdict
from datetime import datetime

from . import db

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def years():
    return [int(r["y"]) for r in db.q("""SELECT substr(played_at,1,4) y, COUNT(*) n FROM matches
                                       WHERE status='finished' AND played_at IS NOT NULL GROUP BY y HAVING n >= 5 ORDER BY y DESC""")]


def _dt(s):
    try:
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _totals(ms):
    n = len(ms)
    if not n:
        return None
    w = sum(1 for m in ms if m["result"] == "W")
    lo = sum(1 for m in ms if m["result"] == "L")
    k = sum(m["kills"] or 0 for m in ms)
    d = sum(m["deaths"] or 0 for m in ms)
    hs_b = [m for m in ms if m["hs_kills"] is not None and m["kills"]]
    dm = [m for m in ms if m["damage"] is not None and m["rounds"]]
    rt = [m["rating"] for m in ms if m["rating"] is not None]
    mins = 0.0
    for m in ms:
        a, b = _dt(m["played_at"]), _dt(m["ended_at"])
        x = (b - a).total_seconds() / 60 if a and b else None
        if x is None or not 5 <= x <= 150:   # sin hora de fin (o rara): ~1,9 min por ronda
            x = 1.9 * (m["rounds"] or (m["my_score"] or 0) + (m["enemy_score"] or 0) or 20)
        mins += x
    return {"matches": n, "wins": w, "losses": lo, "ties": n - w - lo, "winrate": round(100 * w / n, 1),
            "kills": k, "deaths": d, "assists": sum(m["assists"] or 0 for m in ms), "kd": round(k / d, 2) if d else None,
            "hs": round(100 * sum(m["hs_kills"] for m in hs_b) / sum(m["kills"] for m in hs_b), 1) if hs_b else None,
            "adr": round(sum(m["damage"] for m in dm) / sum(m["rounds"] for m in dm), 1) if dm else None,
            "rating": round(sum(rt) / len(rt), 2) if rt else None, "mvps": sum(m["mvps"] or 0 for m in ms),
            "aces": sum(m["k5"] or 0 for m in ms), "k4": sum(m["k4"] or 0 for m in ms), "k3": sum(m["k3"] or 0 for m in ms),
            "rounds": sum(m["rounds"] or 0 for m in ms), "damage": sum(m["damage"] or 0 for m in ms),
            "hours": round(mins / 60, 1)}


def _streaks(ms):
    best = {"W": (0, None, None), "L": (0, None, None)}
    cur, start, n = None, None, 0
    for m in ms:
        r = m["result"]
        if r == cur:
            n += 1
        else:
            cur, n, start = r, 1, m["played_at"]
        if r in best and n > best[r][0]:
            best[r] = (n, start, m["played_at"])
    return {"win": {"n": best["W"][0], "from": best["W"][1], "to": best["W"][2]},
            "loss": {"n": best["L"][0], "from": best["L"][1], "to": best["L"][2]}}


def build(year=None):
    ys = years()
    if not ys:
        return {"ok": False, "years": []}
    year = int(year) if year and int(year) in ys else ys[0]
    y0, y1 = f"{year}-01-01", f"{year + 1}-01-01"
    ms = db.q("""SELECT * FROM matches WHERE status='finished' AND played_at >= ? AND played_at < ?
                 ORDER BY played_at""", (y0, y1))
    prev = db.q("""SELECT * FROM matches WHERE status='finished' AND played_at >= ? AND played_at < ?""",
                (f"{year - 1}-01-01", y0))
    out = {"ok": True, "year": year, "years": ys, "totals": _totals(ms),
           "prev": _totals(prev) if len(prev) >= 20 else None, "streaks": _streaks(ms)}
    me = next((m["my_steamid"] for m in reversed(ms) if m["my_steamid"]), None)
    out["name"] = next((m["my_name"] for m in reversed(ms) if m["my_name"]), "")

    # Premier: primer valor del año, último y máximo (y la evolución, para la gráfica)
    pts = [(m["played_at"], m["premier_new"], m["premier_old"]) for m in ms if m["premier_new"]]
    if pts:
        start = next((p[2] for p in pts if p[2]), pts[0][1])
        peak = max(pts, key=lambda p: p[1])
        gains = [(p[1] - p[2], p[0]) for p in pts if p[2]]
        out["premier"] = {"start": start, "end": pts[-1][1], "peak": peak[1], "peak_at": peak[0], "n": len(pts),
                          "best_gain": max(gains)[0] if gains else None,
                          "line": [[p[0], p[1]] for p in pts]}
    # FACEIT
    fe = [(m["played_at"], m["faceit_elo"]) for m in ms if m["faceit_elo"]]
    if fe:
        out["faceit"] = {"start": fe[0][1], "end": fe[-1][1], "peak": max(x[1] for x in fe), "n": len(fe)}

    # Mapas
    by_map = defaultdict(lambda: [0, 0])
    for m in ms:
        if m["map"]:
            by_map[m["map"]][0] += 1
            by_map[m["map"]][1] += m["result"] == "W"
    maps = sorted(({"map": k, "n": v[0], "wins": v[1], "winrate": round(100 * v[1] / v[0], 1)} for k, v in by_map.items()),
                  key=lambda x: -x["n"])
    out["maps"] = maps[:8]
    ok = [x for x in maps if x["n"] >= 5]
    out["best_map"] = max(ok, key=lambda x: x["winrate"]) if ok else None
    out["worst_map"] = min(ok, key=lambda x: x["winrate"]) if len(ok) >= 2 else None

    # Calendario
    months, wd, hours, days = [0] * 12, [0] * 7, [0] * 24, Counter()
    for m in ms:
        t = _dt(m["played_at"])
        if t:
            months[t.month - 1] += 1
            wd[t.weekday()] += 1
            hours[t.hour] += 1
            days[t.date().isoformat()] += 1
    out["months"] = months
    out["fav_month"] = MONTHS[months.index(max(months))] if any(months) else None
    out["fav_day"] = DAYS[wd.index(max(wd))] if any(wd) else None
    h = hours.index(max(hours)) if any(hours) else None
    out["fav_hour"] = h
    if days:
        dd, dn = days.most_common(1)[0]
        out["busiest"] = {"date": dd, "n": dn}
    out["days_played"] = len(days)

    # Mejor partida (rating, con 15 rondas o más)
    good = [m for m in ms if m["rating"] is not None and (m["rounds"] or 0) >= 15]
    if good:
        b = max(good, key=lambda m: m["rating"])
        out["best_match"] = {k: b[k] for k in ("id", "map", "played_at", "my_score", "enemy_score", "result", "rating",
                                                 "kills", "deaths", "demo_file")}
        out["best_match"]["demo"] = bool(b["demo_file"])
        out["best_match"].pop("demo_file")
    long = max(ms, key=lambda m: (m["my_score"] or 0) + (m["enemy_score"] or 0)) if ms else None
    if long and (long["my_score"] or 0) + (long["enemy_score"] or 0) > 24:
        out["longest"] = {k: long[k] for k in ("id", "map", "played_at", "my_score", "enemy_score", "result")}

    ids = [m["id"] for m in ms]
    idl = ",".join(str(i) for i in ids) or "0"
    # Arma favorita (partidas con demo)
    wk = db.q(f"""SELECT weapon, SUM(kills) k, SUM(hs) hs FROM weapon_kills WHERE match_id IN ({idl})
                  GROUP BY weapon ORDER BY k DESC LIMIT 3""")
    out["weapons"] = wk
    # Compañeros y rivales (partidas con demo)
    if me:
        mates = db.q(f"""SELECT p.steamid, MAX(p.name) name, COUNT(*) n, SUM(m.result='W') w FROM match_players p
                         JOIN matches m ON m.id = p.match_id WHERE p.match_id IN ({idl}) AND p.my_team=1 AND p.steamid != ?
                         GROUP BY p.steamid HAVING n >= 2 ORDER BY n DESC, w DESC LIMIT 3""", (me,))
        out["mates"] = [{**x, "winrate": round(100 * x["w"] / x["n"], 1)} for x in mates]
        # némesis y víctima favorita: de las bajas de las demos
        killed_by, killed = Counter(), Counter()
        names = {}
        for r in db.with_spatial(db.q(f"""SELECT m.id, s.version AS sver FROM matches m JOIN match_spatial s
                                         ON s.match_id = m.id WHERE m.id IN ({idl})""")):
            d = r["data"]
            names.update(d.get("players") or {})
            for k in d.get("kills", []):
                if k.get("tk") or not k.get("a"):
                    continue
                if k["v"] == me and k["a"] != me:
                    killed_by[k["a"]] += 1
                elif k["a"] == me:
                    killed[k["v"]] += 1
        if killed_by:
            sid, n = killed_by.most_common(1)[0]
            out["nemesis"] = {"steamid": sid, "name": names.get(sid, sid), "n": n, "you_killed": killed.get(sid, 0)}
        if killed:
            sid, n = killed.most_common(1)[0]
            out["victim"] = {"steamid": sid, "name": names.get(sid, sid), "n": n}
    # Mejor jugada del año (Buscador de jugadas)
    try:
        from . import jugadas
        top = jugadas.search("played_at >= ? AND played_at < ?", (y0, y1), {"who": "me", "sort": "best", "limit": 1})["items"]
        out["best_play"] = top[0] if top else None
    except Exception as e:
        print("[wrapped] jugadas:", e)
    # XP, inventario y baneos
    xp = db.q("SELECT SUM(xp) xp FROM xp_ledger WHERE at >= ? AND at < ?", (y0, y1))
    out["xp"] = (xp[0]["xp"] if xp else None) or 0
    inv = db.q("SELECT at, total_eur FROM inventory_snapshots WHERE at >= ? AND at < ? ORDER BY at", (y0, y1))
    if len(inv) >= 2:
        out["inventory"] = {"start": inv[0]["total_eur"], "end": inv[-1]["total_eur"], "from": inv[0]["at"], "to": inv[-1]["at"]}
    out["banned_matches"] = sum(1 for m in ms if m["has_banned"])
    return out
