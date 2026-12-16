"""Duelos, tradeos, clutches y economía por ronda, sacados de tus demos.

Usa lo que ya está guardado de cada demo (match_spatial: kills con tick, posiciones y lados; rounds: quién
ganó cada ronda y el valor del equipo de cada bando al acabar la compra).
"""
import json
import math
from collections import defaultdict

from . import db

TICKRATE = 64
TRADE_TICKS = 5 * TICKRATE          # un tradeo: matar al asesino de un compañero en menos de 5 s
NEAR, FAR = 600, 1500               # distancia del duelo en unidades del juego (~ 15 m y ~ 38 m)
BUY_LABELS = {"pistol": "Pistolas", "eco": "Eco", "force": "Force / semi", "full": "Compra completa"}


def _demo_matches(where, args):
    return db.with_spatial(db.q(f"""SELECT m.id, m.map, m.my_steamid, m.played_at, s.version AS sver FROM matches m
                    JOIN match_spatial s ON s.match_id = m.id
                    WHERE {where} ORDER BY m.played_at""", args))


def _rate(w, n):
    return round(100 * w / n, 1) if n else None


# ---------------------------------------------------------------- Duelos
def duels(where, args, full=False):
    ms = _demo_matches(where, args)
    rounds_of = defaultdict(dict)
    if ms:
        ids = ",".join(str(m["id"]) for m in ms)
        for r in db.q(f"SELECT match_id, num, my_side, won FROM rounds WHERE match_id IN ({ids})"):
            rounds_of[r["match_id"]][r["num"]] = r

    op = {"T": [0, 0], "CT": [0, 0]}                    # duelos iniciales: [ganados, perdidos]
    op_map = defaultdict(lambda: [0, 0])
    op_weapon = defaultdict(lambda: [0, 0])
    dist = {"near": [0, 0], "mid": [0, 0], "far": [0, 0]}  # [kills, muertes] a esa distancia
    my_deaths = traded_deaths = 0
    mate_deaths = mate_traded_by_me = 0
    my_trade_kills = 0
    clutch = defaultdict(lambda: [0, 0])                 # X -> [ganados, jugados]
    clutch_list = []
    rounds_total = 0

    for m in ms:
        d = m["data"]
        me, scale = m["my_steamid"], float(d.get("scale") or 5)
        kills = sorted((k for k in d.get("kills", []) if not k.get("tk")), key=lambda k: k["t"])
        by_round = defaultdict(list)
        for k in kills:
            by_round[k["r"]].append(k)
        roster = defaultdict(lambda: defaultdict(set))   # ronda -> lado -> jugadores
        for p in d.get("positions", []):
            if p.get("s"):
                roster[p["r"]][p["s"]].add(p["p"])
        for k in kills:
            if k.get("a") and k.get("as_"):
                roster[k["r"]][k["as_"]].add(k["a"])
            if k.get("v") and k.get("vs"):
                roster[k["r"]][k["vs"]].add(k["v"])
        rinfo = rounds_of[m["id"]]
        rounds_total += len(rinfo)

        for rn, ks in by_round.items():
            my_side = (rinfo.get(rn) or {}).get("my_side") or next(
                (s for s, ps in roster[rn].items() if me in ps), None)
            if not my_side:
                continue
            en_side = "CT" if my_side == "T" else "T"
            # Duelo inicial: la primera baja de la ronda
            f = ks[0]
            if f.get("a") == me or f.get("v") == me:
                won = f.get("a") == me
                op[my_side][0 if won else 1] += 1
                op_map[m["map"]][0 if won else 1] += 1
                op_weapon[f.get("w") or "?"][0 if won else 1] += 1
            for i, k in enumerate(ks):
                # Distancia de cada duelo tuyo
                if k.get("a") and k.get("ax") is not None and k.get("vx") is not None and me in (k["a"], k["v"]):
                    u = math.hypot(k["ax"] - k["vx"], k["ay"] - k["vy"]) * scale
                    b = "near" if u < NEAR else "mid" if u < FAR else "far"
                    dist[b][0 if k["a"] == me else 1] += 1
                # Tradeos
                later = [x for x in ks[i + 1:] if x["t"] - k["t"] <= TRADE_TICKS]
                killer = k.get("a")
                avenged = killer and any(x.get("v") == killer for x in later)
                if k.get("v") == me and killer:
                    my_deaths += 1
                    traded_deaths += 1 if avenged else 0
                elif k.get("v") in roster[rn][my_side] and k.get("v") != me and killer:
                    mate_deaths += 1
                    if any(x.get("v") == killer and x.get("a") == me for x in later):
                        mate_traded_by_me += 1
                        my_trade_kills += 1
            # Clutch: te quedas solo contra X rivales
            alive = {s: set(ps) for s, ps in roster[rn].items()}
            started = None
            for k in ks:
                for s in alive.values():
                    s.discard(k.get("v"))
                mine, them = alive.get(my_side, set()), alive.get(en_side, set())
                if started is None and mine == {me} and them:
                    started = len(them)
                    break
            if started is None and len(roster[rn].get(my_side, ())) == 1 and me in roster[rn].get(my_side, ()):
                started = None  # partidas raras con un solo jugador: no cuentan
            if started:
                won = bool((rinfo.get(rn) or {}).get("won"))
                clutch[started][0 if won else 1] += 1
                clutch_list.append({"match_id": m["id"], "map": m["map"], "round": rn, "vs": started, "won": won,
                                    "played_at": m["played_at"]})

    opening = {s: {"won": v[0], "lost": v[1], "n": sum(v), "rate": _rate(v[0], sum(v))} for s, v in op.items()}
    ow, ol = op["T"][0] + op["CT"][0], op["T"][1] + op["CT"][1]
    opening["all"] = {"won": ow, "lost": ol, "n": ow + ol, "rate": _rate(ow, ow + ol)}
    return {
        "matches": len(ms), "rounds": rounds_total,
        "opening": opening,
        "opening_maps": sorted(({"map": k, "won": v[0], "lost": v[1], "n": sum(v), "rate": _rate(v[0], sum(v))}
                                for k, v in op_map.items()), key=lambda x: -x["n"]),
        "opening_weapons": sorted(({"weapon": k, "won": v[0], "lost": v[1], "n": sum(v), "rate": _rate(v[0], sum(v))}
                                   for k, v in op_weapon.items() if k != "?"), key=lambda x: -x["n"])[:8],
        "distance": [{"key": b, "label": lb, "range": rg, "kills": dist[b][0], "deaths": dist[b][1],
                      "n": sum(dist[b]), "rate": _rate(dist[b][0], sum(dist[b]))}
                     for b, lb, rg in (("near", "Cerca", f"< {NEAR} u · ~15 m"), ("mid", "Media", f"{NEAR}–{FAR} u"),
                                       ("far", "Lejos", f"> {FAR} u · ~38 m"))],
        "trades": {"my_deaths": my_deaths, "traded": traded_deaths, "traded_rate": _rate(traded_deaths, my_deaths),
                   "untraded": my_deaths - traded_deaths,
                   "mate_deaths": mate_deaths, "i_traded": mate_traded_by_me, "i_traded_rate": _rate(mate_traded_by_me, mate_deaths),
                   "trade_kills": my_trade_kills},
        "clutch": [{"vs": x, "won": clutch[x][0], "lost": clutch[x][1], "n": sum(clutch[x]),
                    "rate": _rate(clutch[x][0], sum(clutch[x]))} for x in range(1, 6)],
        "clutch_total": {"won": sum(v[0] for v in clutch.values()), "n": sum(sum(v) for v in clutch.values())},
        "clutch_recent": list(reversed(clutch_list))[:8],
        **({"clutch_list": clutch_list} if full else {}),
    }


# ---------------------------------------------------------------- Zonas por mapa
ZONE_CELL = 48           # tamaño de la casilla (píxeles del radar de 1024) para buscar zonas
ZONE_MIN = 3             # bajas + muertes mínimas para que una zona cuente


def zones(where, args, map_name=None):
    """Dónde mueres, desde dónde te matan y dónde matas, sumando todas tus demos de un mapa."""
    ms = _demo_matches(where, args)
    maps = defaultdict(int)
    for m in ms:
        maps[m["map"]] += 1
    if not map_name or map_name not in maps:
        map_name = max(maps, key=maps.get) if maps else None
    out = {"maps": [{"map": k, "n": v} for k, v in sorted(maps.items(), key=lambda x: -x[1])], "map": map_name,
           "deaths": [], "killers": [], "kills": [], "victims": [], "zones": [], "matches": maps.get(map_name, 0)}
    if not map_name:
        return out
    cells = defaultdict(lambda: {"k": 0, "d": 0, "x": 0.0, "y": 0.0, "n": 0, "l": "", "side": defaultdict(int)})

    def cell(x, y, l, kind, side):
        c = cells[(int(x // ZONE_CELL), int(y // ZONE_CELL), l)]
        c[kind] += 1
        c["x"] += x; c["y"] += y; c["n"] += 1; c["l"] = l
        if side:
            c["side"][side] += 1

    for m in ms:
        if m["map"] != map_name:
            continue
        d = m["data"]
        me = m["my_steamid"]
        out["layers"] = d.get("layers", [""])
        for k in d.get("kills", []):
            if k.get("tk"):
                continue
            if k.get("v") == me and k.get("vx") is not None:
                out["deaths"].append({"x": k["vx"], "y": k["vy"], "l": k.get("vl", ""), "s": k.get("vs"), "w": k.get("w")})
                cell(k["vx"], k["vy"], k.get("vl", ""), "d", k.get("vs"))
                if k.get("ax") is not None and k.get("a") != me:
                    out["killers"].append({"x": k["ax"], "y": k["ay"], "l": k.get("al", ""), "s": k.get("vs"), "w": k.get("w"),
                                           "fx": k["vx"], "fy": k["vy"]})
            elif k.get("a") == me and k.get("ax") is not None:
                out["kills"].append({"x": k["ax"], "y": k["ay"], "l": k.get("al", ""), "s": k.get("as_"), "w": k.get("w"),
                                     "hs": k.get("hs")})
                cell(k["ax"], k["ay"], k.get("al", ""), "k", k.get("as_"))
                if k.get("vx") is not None:
                    out["victims"].append({"x": k["vx"], "y": k["vy"], "l": k.get("vl", "")})
    zs = []
    for c in cells.values():
        if c["k"] + c["d"] < ZONE_MIN:
            continue
        kd = c["k"] / c["d"] if c["d"] else None
        tag = "danger" if c["d"] >= 3 and (kd is None or kd < 0.7) else "strong" if c["k"] >= 3 and (kd is None or kd >= 1.5) else "even"
        zs.append({"x": round(c["x"] / c["n"], 1), "y": round(c["y"] / c["n"], 1), "l": c["l"], "kills": c["k"],
                   "deaths": c["d"], "kd": round(kd, 2) if kd is not None else None, "tag": tag,
                   "side": max(c["side"], key=c["side"].get) if c["side"] else None})
    zs.sort(key=lambda z: (-(z["deaths"] if z["tag"] == "danger" else 0), -(z["kills"] + z["deaths"])))
    out["zones"] = zs[:8]
    from . import callouts
    for z in out["zones"]:
        z["place"] = callouts.zone_at(map_name, z["x"], z["y"], z["l"])
        z["place_name"] = callouts.name(map_name, z["place"])
    return out


# ---------------------------------------------------------------- Tendencia de puntería
def aim_trend(where, args):
    """Puntería partida a partida (de las demos): precisión, primera bala, mira, TTK y HS."""
    rows = []
    for m in _demo_matches(where, args):
        a = (m["data"].get("aim") or {}).get(m["my_steamid"])
        if not a or not a.get("shots"):
            continue
        rows.append({"id": m["id"], "map": m["map"], "played_at": m["played_at"], "acc": a.get("acc"),
                     "first_acc": a.get("first_acc"), "xhair": a.get("xhair"), "ttk": a.get("ttk"),
                     "hs": a.get("hs_hits"), "still": a.get("still"), "shots": a.get("shots"),
                     "sacc": a.get("sacc"), "spray": a.get("spray"), "ttd": a.get("ttd")})
    return rows


# ---------------------------------------------------------------- Objetivos
GOAL_METRICS = {
    "rating": {"label": "Rating", "dec": 2, "higher": True},
    "adr": {"label": "ADR", "dec": 1, "higher": True},
    "kd": {"label": "K/D", "dec": 2, "higher": True},
    "hs": {"label": "% de headshots", "dec": 1, "higher": True, "pct": True},
    "kast": {"label": "KAST", "dec": 1, "higher": True, "pct": True},
    "winrate": {"label": "% de victorias", "dec": 1, "higher": True, "pct": True},
    "deaths": {"label": "Muertes por partida", "dec": 1, "higher": False},
}


def _metric(rows, metric):
    if not rows:
        return None
    if metric == "rating":
        v = [r["rating"] for r in rows if r["rating"] is not None]
        return sum(v) / len(v) if v else None
    if metric == "adr":
        v = [(r["damage"], r["rounds"]) for r in rows if r["damage"] is not None and r["rounds"]]
        return sum(a for a, _ in v) / sum(b for _, b in v) if v else None
    if metric == "kd":
        d = sum(r["deaths"] or 0 for r in rows)
        return sum(r["kills"] or 0 for r in rows) / d if d else None
    if metric == "hs":
        v = [r for r in rows if r["hs_kills"] is not None]
        k = sum(r["kills"] or 0 for r in v)
        return 100 * sum(r["hs_kills"] for r in v) / k if k else None
    if metric == "kast":
        v = [r for r in rows if r["kast_rounds"] is not None and r["rounds"]]
        return 100 * sum(r["kast_rounds"] for r in v) / sum(r["rounds"] for r in v) if v else None
    if metric == "winrate":
        return 100 * sum(r["result"] == "W" for r in rows) / len(rows)
    if metric == "deaths":
        return sum(r["deaths"] or 0 for r in rows) / len(rows)
    return None


def goals():
    saved = json.loads(db.get_setting("goals") or "[]")
    rows = db.q("""SELECT result, rating, kills, deaths, damage, rounds, hs_kills, kast_rounds FROM matches
                   WHERE status='finished' ORDER BY played_at DESC LIMIT 200""")
    out = []
    for g in saved:
        meta = GOAL_METRICS.get(g.get("metric"))
        if not meta:
            continue
        n = max(3, min(50, int(g.get("last") or 10)))
        cur, prev, allv = _metric(rows[:n], g["metric"]), _metric(rows[n:2 * n], g["metric"]), _metric(rows, g["metric"])
        tgt = float(g["target"])
        done = cur is not None and (cur >= tgt if meta["higher"] else cur <= tgt)
        if cur is None:
            prog = 0
        elif meta["higher"]:
            prog = max(0, min(100, 100 * cur / tgt)) if tgt else 100
        else:
            prog = max(0, min(100, 100 * tgt / cur)) if cur else 100
        out.append({**g, **meta, "last": n, "current": cur, "previous": prev, "overall": allv, "done": done,
                    "progress": round(prog, 1)})
    sugg = {k: _metric(rows[:10], k) for k in GOAL_METRICS}
    return {"goals": out, "metrics": GOAL_METRICS, "now": sugg}


def save_goals(items):
    clean = []
    for g in items[:12]:
        if g.get("metric") in GOAL_METRICS:
            try:
                clean.append({"metric": g["metric"], "target": float(g["target"]), "last": int(g.get("last") or 10)})
            except (TypeError, ValueError):
                continue
    db.set_setting("goals", json.dumps(clean))
    return clean


# ---------------------------------------------------------------- Economía
def buy_type(num, team_equip, half=12):
    if num in (1, half + 1):
        return "pistol"
    if team_equip is None:
        return None
    return "eco" if team_equip < 1500 else "force" if team_equip < 3500 else "full"


def economy(where, args):
    rows = db.q(f"""SELECT r.match_id, r.num, r.my_side, r.won, r.kills, r.damage, r.died, r.my_equip, r.team_equip,
                           r.enemy_equip, m.rounds total FROM rounds r JOIN matches m ON m.id = r.match_id
                    WHERE r.team_equip IS NOT NULL AND m.id IN (SELECT id FROM matches WHERE {where})
                    ORDER BY r.match_id, r.num""", args)
    if not rows:
        return {"rounds": 0}
    for r in rows:
        r["mine"] = buy_type(r["num"], r["team_equip"])
        r["theirs"] = buy_type(r["num"], r["enemy_equip"])

    def stats(sel):
        n = len(sel)
        return {"n": n, "won": sum(r["won"] or 0 for r in sel), "rate": _rate(sum(r["won"] or 0 for r in sel), n),
                "kpr": round(sum(r["kills"] or 0 for r in sel) / n, 2) if n else None,
                "adr": round(sum(r["damage"] or 0 for r in sel) / n, 1) if n else None,
                "survive": _rate(sum(1 for r in sel if not r["died"]), n)}

    types = list(BUY_LABELS)
    by_type = [{"type": t, "label": BUY_LABELS[t], **stats([r for r in rows if r["mine"] == t]),
                "T": stats([r for r in rows if r["mine"] == t and r["my_side"] == "T"]),
                "CT": stats([r for r in rows if r["mine"] == t and r["my_side"] == "CT"])} for t in types]
    matrix = [{"mine": a, "theirs": b, **stats([r for r in rows if r["mine"] == a and r["theirs"] == b])}
              for a in types if a != "pistol" for b in types if b != "pistol"]

    # Tras ganar / perder la ronda de pistolas: ¿conviertes la segunda ronda?
    idx = {(r["match_id"], r["num"]): r for r in rows}
    conv_w, conv_l = [], []
    for r in rows:
        if r["mine"] == "pistol":
            nxt = idx.get((r["match_id"], r["num"] + 1))
            if nxt:
                (conv_w if r["won"] else conv_l).append(nxt)
    # Tú sin comprar mientras tu equipo compra completo (desincronizado)
    desync = [r for r in rows if r["mine"] == "full" and (r["my_equip"] or 0) < 2000]
    return {
        "rounds": len(rows), "matches": len({r["match_id"] for r in rows}),
        "by_type": by_type, "matrix": matrix, "labels": BUY_LABELS,
        "after_pistol_win": stats(conv_w), "after_pistol_loss": stats(conv_l),
        "anti_eco": stats([r for r in rows if r["mine"] == "full" and r["theirs"] == "eco"]),
        "upset": stats([r for r in rows if r["mine"] in ("eco", "force") and r["theirs"] == "full"]),
        "desync": {"n": len(desync), "won": sum(r["won"] or 0 for r in desync),
                   "of_full": sum(1 for r in rows if r["mine"] == "full")},
        "avg_equip": {s: round(sum(r["my_equip"] or 0 for r in rows if r["my_side"] == s) /
                               max(1, sum(1 for r in rows if r["my_side"] == s))) for s in ("T", "CT")},
    }
