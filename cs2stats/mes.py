"""Tu mes en CS2 (Extras): resumen de un mes con lo mejor, tus mapas, Premier, FACEIT, logros, nivel y retos."""
from datetime import datetime, timedelta

from . import db


def months():
    rows = db.q("""SELECT substr(played_at, 1, 7) m, count(*) n FROM matches
                   WHERE status='finished' AND played_at IS NOT NULL AND COALESCE(mode,'') NOT IN ('custom')
                   GROUP BY m ORDER BY m DESC""")
    return [{"month": r["m"], "matches": r["n"]} for r in rows if r["m"]]


def _bounds(month):
    y, m = (int(x) for x in month.split("-"))
    start = datetime(y, m, 1)
    end = datetime(y + (m == 12), m % 12 + 1, 1)
    return start, end


def summary(month=None):
    ms_all = months()
    if not month:
        month = ms_all[0]["month"] if ms_all else datetime.now().strftime("%Y-%m")
    start, end = _bounds(month)
    a, b = start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")
    ms = db.q("""SELECT id, map, mode, played_at, result, my_score, enemy_score, rounds, kills, deaths, assists, hs_kills,
                        damage, mvps, k3, k4, k5, rating, premier_old, premier_new, faceit_elo, faceit_delta, source
                 FROM matches WHERE status='finished' AND COALESCE(mode,'') NOT IN ('custom')
                   AND played_at >= ? AND played_at < ? ORDER BY played_at""", (a, b))
    out = {"month": month, "months": ms_all, "matches": len(ms)}
    if not ms:
        return out
    n = len(ms)
    k = sum(m["kills"] or 0 for m in ms)
    d = sum(m["deaths"] or 0 for m in ms)
    hs = [m for m in ms if m["hs_kills"] is not None]
    dm = [m for m in ms if m["damage"] is not None and m["rounds"]]
    rt = [m["rating"] for m in ms if m["rating"] is not None]
    w = sum(m["result"] == "W" for m in ms)
    out["kpis"] = {
        "wins": w, "losses": sum(m["result"] == "L" for m in ms), "ties": sum(m["result"] == "T" for m in ms),
        "winrate": round(100 * w / n, 1), "kills": k, "kd": round(k / max(1, d), 2),
        "hs": round(100 * sum(m["hs_kills"] for m in hs) / max(1, sum(m["kills"] or 0 for m in hs)), 1) if hs else None,
        "adr": round(sum(m["damage"] for m in dm) / max(1, sum(m["rounds"] for m in dm)), 1) if dm else None,
        "rating": round(sum(rt) / len(rt), 2) if rt else None,
        "mvps": sum(m["mvps"] or 0 for m in ms), "aces": sum(m["k5"] or 0 for m in ms),
        "multi": sum((m["k3"] or 0) + (m["k4"] or 0) + (m["k5"] or 0) for m in ms),
        "days": len({(m["played_at"] or "")[:10] for m in ms}),
    }
    # Mejor partida: rating si lo hay; si no, bajas y resultado
    best = max(ms, key=lambda m: ((m["rating"] if m["rating"] is not None else -1), m["result"] == "W", m["kills"] or 0))
    out["best"] = {k2: best[k2] for k2 in ("id", "map", "mode", "played_at", "result", "my_score", "enemy_score", "kills",
                                           "deaths", "assists", "rating")}
    maps = {}
    for m in ms:
        e = maps.setdefault(m["map"] or "?", {"map": m["map"] or "?", "matches": 0, "wins": 0})
        e["matches"] += 1
        e["wins"] += m["result"] == "W"
    mp = sorted(maps.values(), key=lambda x: (-x["matches"], -x["wins"]))
    for e in mp:
        e["winrate"] = round(100 * e["wins"] / e["matches"], 1)
    out["maps"] = mp
    good = [e for e in mp if e["matches"] >= 3]
    out["best_map"] = max(good, key=lambda e: (e["winrate"], e["matches"])) if good else None
    # Racha de victorias más larga del mes
    run = top = 0
    for m in ms:
        run = run + 1 if m["result"] == "W" else 0
        top = max(top, run)
    out["best_streak"] = top
    # Premier: primero y último del mes, y el máximo
    pr = [m for m in ms if m["premier_new"]]
    if pr:
        first = pr[0]["premier_old"] or pr[0]["premier_new"]
        out["premier"] = {"start": first, "end": pr[-1]["premier_new"], "peak": max(m["premier_new"] for m in pr),
                          "delta": pr[-1]["premier_new"] - first, "matches": len(pr)}
    # FACEIT: ELO apuntado por la app ese mes
    fc = [m for m in ms if m["faceit_elo"] is not None]
    fn = sum(m["mode"] == "faceit" for m in ms)
    if fn:
        out["faceit"] = {"matches": fn, "start": fc[0]["faceit_elo"] - (fc[0]["faceit_delta"] or 0) if fc else None,
                         "end": fc[-1]["faceit_elo"] if fc else None}
    # Nivel de la app (XP): cómo empezó y acabó el mes
    try:
        from . import xp
        tl = xp.timeline()
        before = [t for t in tl if t[0] and t[0] < a]
        inside = [t for t in tl if t[0] and a <= t[0] < b]
        if inside:
            s0 = before[-1] if before else (None, 0, 1, 0)
            out["level"] = {"start": {"prestige": s0[1], "level": s0[2]}, "end": {"prestige": inside[-1][1], "level": inside[-1][2]},
                            "xp": inside[-1][3] - s0[3]}
    except Exception as e:
        print("[mes] nivel:", e)
    # Logros conseguidos ese mes
    try:
        from . import logros
        got = []
        for it in logros.compute()["items"]:
            for i, t in enumerate(it["tiers"]):
                g = t["got"]
                if g and a <= (g.get("date") or "") < b:
                    got.append({"name": it["name"], "icon": it["icon"], "tier": i if it["tiered"] else None,
                                "date": g["date"], "secret": it["secret"]})
        out["logros"] = sorted(got, key=lambda x: x["date"])
    except Exception as e:
        print("[mes] logros:", e)
    # Retos semanales cumplidos en las semanas de ese mes
    try:
        from . import retos
        done = xp_r = 0
        ws = retos.monday(start)
        while ws < end:
            wm = [m for m in db.q(f"SELECT {retos.COLS} FROM matches WHERE status='finished' AND COALESCE(mode,'') NOT IN ('custom') "
                                  "AND played_at >= ? AND played_at < ? ORDER BY played_at",
                                  (ws.isoformat(timespec="seconds"), (ws + timedelta(days=7)).isoformat(timespec="seconds")))
                  if a <= m["played_at"] < b]
            for c, dif in retos.pick(ws):
                if wm and retos.run(c, dif, wm)[2]:
                    done += 1
                    xp_r += retos.REWARD[dif]
            ws += timedelta(days=7)
        out["retos"] = {"done": done, "xp": xp_r}
    except Exception as e:
        print("[mes] retos:", e)
    return out
