"""Análisis por nivel: tu juego frente al de cada rango de Premier, puntería (tiempo hasta la baja y
colocación de la mira), zonas del cuerpo donde impactan los disparos, rendimiento según la ventaja
numérica y rol detectado por mapa.

Todo sale de tus demos: en cada una están los 10 jugadores con su puntería (heat.py), sus bajas por
ronda, sus granadas y su posición cada 2 s, y match_players guarda el Premier de cada uno. Los otros
jugadores de tus partidas son la referencia de cada rango; si un rango tiene pocos jugadores medidos,
sus valores se estiman con la tendencia de todos los demás (y se marca como estimado).
"""
import statistics
from collections import defaultdict

from . import db

TICKRATE = 64
TRADE_TICKS = 5 * TICKRATE
MIN_BAND = 8          # jugadores medidos para dar un rango como «medido»
MIN_SIDE_ROUNDS = 12  # rondas en un lado de un mapa para detectar el rol

# Franjas de Premier con el color de CS2
BANDS = [
    {"id": 0, "lo": 0, "hi": 4999, "name": "0–4.999", "color": "#b0c3d9"},
    {"id": 5000, "lo": 5000, "hi": 9999, "name": "5.000–9.999", "color": "#5e98d9"},
    {"id": 10000, "lo": 10000, "hi": 14999, "name": "10.000–14.999", "color": "#4b69ff"},
    {"id": 15000, "lo": 15000, "hi": 19999, "name": "15.000–19.999", "color": "#8847ff"},
    {"id": 20000, "lo": 20000, "hi": 24999, "name": "20.000–24.999", "color": "#d32ce6"},
    {"id": 25000, "lo": 25000, "hi": 29999, "name": "25.000–29.999", "color": "#eb4b4b"},
    {"id": 30000, "lo": 30000, "hi": 10 ** 6, "name": "30.000+", "color": "#e4ae39"},
]

# Métricas: clave, nombre, ¿más es mejor?, decimales, sufijo
METRICS = [
    ("rating", "Rating", True, 2, ""),
    ("adr", "ADR", True, 1, ""),
    ("kast", "KAST", True, 1, " %"),
    ("hs_kills", "Bajas a la cabeza", True, 1, " %"),
    ("acc", "Precisión", True, 1, " %"),
    ("sacc", "Precisión con el rival a la vista", True, 1, " %"),
    ("first_acc", "Precisión de la primera bala", True, 1, " %"),
    ("spray", "Precisión en ráfaga", True, 1, " %"),
    ("hs_hits", "Impactos a la cabeza", True, 1, " %"),
    ("xhair", "Colocación de la mira", False, 1, "°"),
    ("ttd", "Tiempo hasta el daño", False, 0, " ms"),
    ("ttk", "Tiempo hasta la baja", False, 0, " ms"),
    ("onetap", "Bajas de un disparo", True, 0, " %"),
    ("still", "Disparos parado", True, 1, " %"),
    ("blind_r", "Rivales cegados por ronda", True, 2, ""),
    ("util_r", "Daño de granadas por ronda", True, 1, ""),
]
MINFO = {m[0]: m for m in METRICS}
# Los seis rasgos del hexágono
HEX = [
    ("first_acc", "Puntería"),
    ("xhair", "Mira"),
    ("ttd", "Rapidez"),            # tiempo hasta el daño desde que aparece el rival (antes, el TTK)
    ("hs_hits", "Cabeza"),
    ("blind_r", "Utilidad"),
    ("adr", "Impacto"),
]
GROUPS = ["head", "chest", "stomach", "arms", "legs"]


def band_of(premier):
    if premier is None:
        return None
    return next((b for b in BANDS if b["lo"] <= premier <= b["hi"]), None)


# ================================================================ muestras: un jugador en una partida
def _demo_matches(where="1=1", args=(), all_accounts=False):
    q = db.q_all if all_accounts else db.q
    rows = q(f"""SELECT m.id, m.map, m.mode, m.my_steamid, m.played_at, m.result, m.rounds, m.rating,
                        s.version AS sver FROM matches m JOIN match_spatial s ON s.match_id = m.id
                 WHERE m.status='finished' AND ({where}) ORDER BY m.played_at DESC""", args)
    return db.with_spatial(rows)


def _player_rows(ids):
    out = defaultdict(dict)
    if ids:
        for r in db.q_all(f"SELECT * FROM match_players WHERE match_id IN ({','.join(str(int(i)) for i in ids)})"):
            out[r["match_id"]][str(r["steamid"])] = r
    return out


def _util_by_player(d):
    out = defaultdict(lambda: {"en": 0.0, "dmg": 0.0, "flash": 0})
    for u in d.get("utility", []):
        o = out[u.get("p")]
        if u["k"] == "flash":
            o["flash"] += 1
            o["en"] += u.get("en") or 0
        elif u["k"] in ("he", "molotov"):
            o["dmg"] += u.get("dmg") or 0
    return out


def _sample(m, sid, aim, pr, util):
    """Métricas de un jugador en una partida."""
    rounds = m.get("rounds") or 0
    s = {"sid": sid, "match": m["id"], "premier": None}
    if pr:
        s.update(rating=pr.get("rating"), adr=pr.get("adr"), kast=pr.get("kast"),
                 hs_kills=round(100 * pr["hs_kills"] / pr["kills"], 1) if pr.get("kills") and pr.get("hs_kills") is not None else None)
        # El nivel del jugador en esa partida es el Premier con el que la empezó (el de después ya lleva lo
        # que ganó o perdió en ella, ±300). Las demos antiguas solo guardaban el de después
        pre = pr.get("premier_old") or pr.get("premier")
        if m.get("mode") == "premier" and (pre or 0) >= 1000:
            s["premier"] = pre
    if aim:
        for k in ("acc", "sacc", "first_acc", "spray", "hs_hits", "xhair", "ttd", "ttk", "onetap", "still"):
            s[k] = aim.get(k)
        s["groups"] = aim.get("groups") or {}
    if rounds:
        u = util.get(sid) or {}
        s["blind_r"] = round((u.get("en") or 0) / rounds, 3)
        s["util_r"] = round((u.get("dmg") or 0) / rounds, 2)
    return s


def _samples(ms, mine_only=False):
    pl = _player_rows([m["id"] for m in ms])
    out = []
    for m in ms:
        d, me = m["data"], str(m["my_steamid"])
        util = _util_by_player(d)
        aims = d.get("aim") or {}
        for sid in set(aims) | set(pl[m["id"]]):
            if mine_only != (sid == me):
                continue
            out.append(_sample(m, sid, aims.get(sid), pl[m["id"]].get(sid), util))
    return out


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def _agg(samples):
    out = {}
    for k, *_ in METRICS:
        vals = [s.get(k) for s in samples]
        out[k] = _median(vals) if k in ("ttk", "xhair", "ttd") else _mean(vals)   # tiempos y mira: la mediana (valores sueltos muy altos)
    g = defaultdict(float)
    for s in samples:
        tot = sum((s.get("groups") or {}).get(x, 0) for x in GROUPS)
        if tot:
            for x in GROUPS:
                g[x] += (s["groups"].get(x, 0)) / tot
    n_g = sum(1 for s in samples if sum((s.get("groups") or {}).get(x, 0) for x in GROUPS))
    out["groups"] = {x: round(100 * g[x] / n_g, 1) for x in GROUPS} if n_g else None
    out["n"] = len(samples)
    return out


def _trend(samples, key):
    """Recta mínimos cuadrados premier -> métrica (para estimar rangos con pocos datos)."""
    pts = [(s["premier"], s[key]) for s in samples if s.get("premier") and s.get(key) is not None]
    if len(pts) < 12:
        return None
    mx, my = _mean([p[0] for p in pts]), _mean([p[1] for p in pts])
    var = sum((x - mx) ** 2 for x, _ in pts)
    if not var:
        return None
    slope = sum((x - mx) * (y - my) for x, y in pts) / var
    lo, hi = min(p[0] for p in pts), max(p[0] for p in pts)
    return slope, my - slope * mx, lo, hi, [y for _, y in pts]


def _score(value, pool, higher):
    """0–100: qué parte de los jugadores de referencia lo hace peor que este valor."""
    vals = [v for v in pool if v is not None]
    if value is None or not vals:
        return None
    worse = sum(1 for v in vals if (v < value if higher else v > value)) + 0.5 * sum(1 for v in vals if v == value)
    return round(100 * worse / len(vals))


# ================================================================ comparativa con tu nivel
def level(where="1=1", args=(), band_id=None):
    mine_ms = _demo_matches(where, args)
    me = _samples(mine_ms, mine_only=True)
    # Referencia: los demás jugadores de todas tus demos (de cualquier cuenta: es solo referencia)
    pool = [s for s in _samples(_demo_matches(all_accounts=True)) if s["sid"] not in _my_ids()]
    rated = [s for s in pool if s.get("premier")]
    my = _agg(me)

    cur = db.q1("SELECT premier_new FROM matches WHERE premier_new IS NOT NULL ORDER BY played_at DESC LIMIT 1")
    my_premier = cur["premier_new"] if cur else None
    my_band = band_of(my_premier)

    bands = []
    for b in BANDS:
        ss = [s for s in rated if b["lo"] <= s["premier"] <= b["hi"]]
        a = _agg(ss)
        estimated = len(ss) < MIN_BAND
        if estimated:
            mid = (b["lo"] + min(b["hi"], 33000)) / 2
            est = {}
            for k, *_ in METRICS:
                tr = _trend(rated, k)
                if tr:
                    slope, icpt, lo, hi, vals = tr
                    x = max(lo - 5000, min(hi + 5000, mid))   # sin alejarse mucho de lo medido
                    v = slope * x + icpt
                    est[k] = max(min(vals), min(max(vals), v)) if vals else v
                else:
                    est[k] = a.get(k)
            est["groups"] = a.get("groups") or _agg(rated).get("groups")
            est["n"] = len(ss)
            a = est
        bands.append({**b, "n": len(ss), "estimated": estimated, "stats": a,
                      "available": not estimated or any(a.get(k) is not None for k, *_ in METRICS)})

    sel = next((b for b in bands if b["id"] == band_id), None) or \
        next((b for b in bands if my_band and b["id"] == my_band["id"]), None) or \
        max(bands, key=lambda b: b["n"])
    nxt = next((b for b in bands if b["lo"] > sel["lo"]), None)

    hexagon = []
    for k, label in HEX:
        higher = MINFO[k][2]
        poolv = [s.get(k) for s in pool]
        hexagon.append({"key": k, "label": label, "me": _score(my.get(k), poolv, higher),
                        "band": _score(sel["stats"].get(k), poolv, higher),
                        "me_v": my.get(k), "band_v": sel["stats"].get(k)})

    return {"matches": len(mine_ms), "pool": len(pool), "rated": len(rated), "my_premier": my_premier,
            "my_band": my_band["id"] if my_band else None, "band": sel["id"],
            "bands": [{k: b[k] for k in ("id", "name", "color", "n", "estimated", "available")} for b in bands],
            "metrics": [{"key": k, "label": l, "higher": h, "dec": d, "suf": s} for k, l, h, d, s in METRICS],
            "me": my, "sel": sel["stats"], "next": ({"id": nxt["id"], "name": nxt["name"], "stats": nxt["stats"],
                                                       "estimated": nxt["estimated"]} if nxt else None),
            "hexagon": hexagon, "aim_trend": _aim_trend(mine_ms)}


def _my_ids():
    from . import importer
    return set(importer.my_ids())


def _aim_trend(ms):
    out = []
    for m in reversed(ms[:30]):
        a = (m["data"].get("aim") or {}).get(str(m["my_steamid"]))
        if a:
            out.append({"id": m["id"], "map": m["map"], "played_at": m["played_at"], "ttk": a.get("ttk"),
                        "xhair": a.get("xhair"), "first_acc": a.get("first_acc"), "still": a.get("still"),
                        "ttd": a.get("ttd"), "sacc": a.get("sacc"), "spray": a.get("spray")})
    return out


# ================================================================ rondas: vivos de cada lado tras cada baja
def _rounds_info(ids):
    out = defaultdict(dict)
    if ids:
        for r in db.q(f"SELECT match_id, num, my_side, won FROM rounds WHERE match_id IN ({','.join(str(int(i)) for i in ids)})"):
            out[r["match_id"]][r["num"]] = r
    return out


def _rosters(d):
    """Jugadores de cada lado en cada ronda (posiciones cada 2 s y bajas)."""
    roster = defaultdict(lambda: defaultdict(set))
    for p in d.get("positions", []):
        if p.get("s"):
            roster[p["r"]][p["s"]].add(p["p"])
    for k in d.get("kills", []):
        if k.get("a") and k.get("as_"):
            roster[k["r"]][k["as_"]].add(k["a"])
        if k.get("v") and k.get("vs"):
            roster[k["r"]][k["vs"]].add(k["v"])
    return roster


def advantage(where="1=1", args=()):
    ms = _demo_matches(where, args)
    rinfo = _rounds_info([m["id"] for m in ms])
    states = defaultdict(lambda: [0, 0])     # (míos, rivales) -> [rondas, ganadas]
    after_open = {"kill": [0, 0], "death": [0, 0]}
    thrown, comebacks, rounds_n = [], [], 0
    my_open = {"kill": [0, 0], "death": [0, 0]}   # la primera baja de la ronda la haces / la sufres tú
    for m in ms:
        d, me = m["data"], str(m["my_steamid"])
        roster = _rosters(d)
        by_r = defaultdict(list)
        for k in sorted(d.get("kills", []), key=lambda k: k["t"]):
            by_r[k["r"]].append(k)
        for rn, ri in rinfo[m["id"]].items():
            side = ri.get("my_side")
            if side not in ("T", "CT") or ri.get("won") is None:
                continue
            en = "CT" if side == "T" else "T"
            mine, them = set(roster[rn].get(side, ())), set(roster[rn].get(en, ()))
            if len(mine) < 2 or len(them) < 2:
                continue
            rounds_n += 1
            won = bool(ri["won"])
            seen = {(len(mine), len(them))}
            best_adv, worst = 0, 0
            for i, k in enumerate(by_r.get(rn, [])):
                v = k.get("v")
                if v in mine:
                    mine.discard(v)
                elif v in them:
                    them.discard(v)
                else:
                    continue
                if i == 0:
                    key = "kill" if k.get("vs") == en else "death"
                    after_open[key][0] += 1; after_open[key][1] += won
                    if k.get("a") == me and k.get("vs") == en:
                        my_open["kill"][0] += 1; my_open["kill"][1] += won
                    elif v == me:
                        my_open["death"][0] += 1; my_open["death"][1] += won
                if mine and them:
                    seen.add((len(mine), len(them)))
                    best_adv = max(best_adv, len(mine) - len(them))
                    worst = min(worst, len(mine) - len(them))
            for st in seen:
                states[st][0] += 1; states[st][1] += won
            if best_adv >= 2 and not won:
                thrown.append({"match_id": m["id"], "map": m["map"], "played_at": m["played_at"], "round": rn,
                               "side": side, "adv": best_adv})
            if worst <= -2 and won:
                comebacks.append({"match_id": m["id"], "map": m["map"], "played_at": m["played_at"], "round": rn,
                                  "side": side, "adv": -worst})
    grid = [{"me": a, "them": b, "n": n, "win": round(100 * w / n, 1)} for (a, b), (n, w) in states.items() if a <= 5 and b <= 5]
    pct = lambda x: round(100 * x[1] / x[0], 1) if x[0] else None
    return {"matches": len(ms), "rounds": rounds_n, "grid": grid,
            "after_open": {k: {"n": v[0], "win": pct(v)} for k, v in after_open.items()},
            "my_open": {k: {"n": v[0], "win": pct(v)} for k, v in my_open.items()},
            "thrown": thrown[:40], "thrown_n": len(thrown), "comebacks": comebacks[:40], "comebacks_n": len(comebacks)}


# ================================================================ rol detectado por mapa
ROLE_INFO = {
    "awp": ("AWPer", "Llevas el AWP: buena parte de tus bajas son con él."),
    "entry": ("Entry", "Abres las rondas: estás en el primer duelo mucho más que el resto."),
    "agresivo": ("Agresivo", "Buscas el primer duelo como CT en lugar de esperar."),
    "lurker": ("Lurker", "Juegas lejos de tu equipo: vas por tu cuenta y cierras por detrás."),
    "ancla": ("Ancla", "Aguantas tu zona solo, lejos del resto del equipo."),
    "soporte": ("Soporte", "Pones más utilidad que el resto para que tus compañeros entren."),
    "rifler": ("Rifler", "Juegas equilibrado: ni abres siempre ni vas solo."),
}


def roles(where="1=1", args=()):
    ms = _demo_matches(where, args)
    rinfo = _rounds_info([m["id"] for m in ms])
    acc = defaultdict(lambda: defaultdict(float))   # (mapa, lado) -> sumas
    for m in ms:
        d, me = m["data"], str(m["my_steamid"])
        roster = _rosters(d)
        side_of = {rn: ri.get("my_side") for rn, ri in rinfo[m["id"]].items()}
        by_r = defaultdict(list)
        for k in sorted(d.get("kills", []), key=lambda k: k["t"]):
            by_r[k["r"]].append(k)
        for rn, side in side_of.items():
            if side not in ("T", "CT"):
                continue
            a = acc[(m["map"], side)]
            a["rounds"] += 1
            team = roster[rn].get(side, set())
            a["others_rounds"] += max(0, len(team) - 1)
            ks = by_r.get(rn, [])
            if ks:
                f = ks[0]
                if f.get("a") == me:
                    a["open_k"] += 1
                if f.get("v") == me:
                    a["open_d"] += 1
                a["open_team"] += sum(1 for p in team if p != me and (f.get("a") == p or f.get("v") == p))
            for i, k in enumerate(ks):
                if k.get("a") == me and not k.get("tk"):
                    a["kills"] += 1
                    if "awp" in (k.get("w") or ""):
                        a["awp"] += 1
                    # tradeo: matas a quien acaba de matar a un compañero
                    if any(x.get("a") == k.get("v") and x.get("v") in team and x.get("v") != me and 0 <= k["t"] - x["t"] <= TRADE_TICKS
                           for x in ks[:i]):
                        a["trades"] += 1
        for u in d.get("utility", []):
            side = side_of.get(u["r"])
            if u["k"] != "flash" or side not in ("T", "CT") or u.get("s") != side:
                continue
            a = acc[(m["map"], side)]
            if u.get("p") == me:
                a["flash"] += 1
            elif u.get("p") in roster[u["r"]].get(side, set()):
                a["flash_team"] += 1
        _iso(d, me, side_of, acc, m["map"])   # distancia al compañero vivo más cercano (cada 2 s)
    out = defaultdict(dict)
    for (mp, side), a in acc.items():
        out[mp][side] = _role(side, a)
    perf = {r["map"]: r for r in db.q(f"""SELECT map, COUNT(*) n, SUM(result='W') w, AVG(rating) rating,
                        SUM(kills) k, SUM(deaths) d,
                        SUM(CASE WHEN damage IS NOT NULL THEN damage END) dmg,
                        SUM(CASE WHEN damage IS NOT NULL THEN rounds END) dr
                        FROM matches WHERE status='finished' AND ({where}) AND map IS NOT NULL GROUP BY map""", args)}
    maps = []
    for mp in sorted(set(out) | set(perf), key=lambda x: -(perf.get(x, {}).get("n") or 0)):
        p = perf.get(mp) or {}
        maps.append({"map": mp, "matches": p.get("n") or 0,
                     "winrate": round(100 * (p.get("w") or 0) / p["n"], 1) if p.get("n") else None,
                     "rating": round(p["rating"], 2) if p.get("rating") else None,
                     "kd": round(p["k"] / p["d"], 2) if p.get("d") else None,
                     "adr": round(p["dmg"] / p["dr"], 1) if p.get("dr") else None,
                     "demos": sum(1 for m in ms if m["map"] == mp),
                     "T": out.get(mp, {}).get("T"), "CT": out.get(mp, {}).get("CT")})
    return {"matches": len(ms), "maps": maps}


def _iso(d, me, side_of, acc, mp):
    """Suma, por lado, tu distancia al compañero vivo más cercano y la media de la de tus compañeros."""
    import math
    groups = defaultdict(list)   # muestras del mismo instante: posiciones consecutivas de la misma ronda
    last_r, bucket, seen = None, [], set()
    for p in d.get("positions", []):
        if p["r"] != last_r or p["p"] in seen:   # nuevo instante (cada 2 s se repiten los jugadores)
            if bucket:
                groups[last_r].append(bucket)
            bucket, seen, last_r = [], set(), p["r"]
        bucket.append(p)
        seen.add(p["p"])
    if bucket:
        groups[last_r].append(bucket)
    for rn, snaps in groups.items():
        side = side_of.get(rn)
        if side not in ("T", "CT"):
            continue
        a = acc[(mp, side)]
        for snap in snaps:
            team = [p for p in snap if p.get("s") == side]
            if len(team) < 2:
                continue

            def near(p):
                return min(math.hypot(p["x"] - q["x"], p["y"] - q["y"]) for q in team if q is not p)
            mine = next((p for p in team if p["p"] == me), None)
            if not mine:
                continue
            others = [near(p) for p in team if p is not mine]
            a["iso_me"] += near(mine)
            a["iso_team"] += sum(others) / len(others)
            a["iso_n"] += 1


def _role(side, a):
    r = a["rounds"]
    if r < MIN_SIDE_ROUNDS:
        return {"rounds": int(r), "role": None}
    open_me = (a["open_k"] + a["open_d"]) / r
    open_team = a["open_team"] / a["others_rounds"] if a["others_rounds"] else 0.2
    flash_me = a["flash"] / r
    flash_team = a["flash_team"] / a["others_rounds"] if a["others_rounds"] else None
    iso = a["iso_me"] / a["iso_team"] if a["iso_team"] else None
    awp = a["awp"] / a["kills"] if a["kills"] else 0
    f = {"open": round(100 * open_me, 1), "open_team": round(100 * open_team, 1),
         "open_win": round(100 * a["open_k"] / (a["open_k"] + a["open_d"]), 1) if a["open_k"] + a["open_d"] else None,
         "flash": round(flash_me, 2), "flash_team": round(flash_team, 2) if flash_team is not None else None,
         "iso": round(iso, 2) if iso else None, "awp": round(100 * awp, 1),
         "trades": round(100 * a["trades"] / a["kills"], 1) if a["kills"] else None, "kpr": round(a["kills"] / r, 2)}
    cands = []
    if awp >= 0.35:
        cands.append(("awp", 10))
    if open_team and open_me >= open_team * 1.3:
        cands.append(("entry" if side == "T" else "agresivo", open_me / open_team))
    if iso and iso >= 1.35:
        cands.append(("lurker" if side == "T" else "ancla", iso))
    if flash_team and flash_me >= flash_team * 1.3:
        cands.append(("soporte", flash_me / flash_team))
    role = max(cands, key=lambda c: c[1])[0] if cands else "rifler"
    why = []
    if f["awp"] >= 20:
        why.append(f"{f['awp']:.0f} % de tus bajas con AWP")
    why.append(f"en el primer duelo del {f['open']:.0f} % de las rondas (tus compañeros: {f['open_team']:.0f} %)")
    if f["flash_team"] is not None:
        why.append(f"{f['flash']:.2f} flashes por ronda (tus compañeros: {f['flash_team']:.2f})".replace(".", ","))
    if f["iso"]:
        why.append(f"{'el doble de' if f['iso'] >= 1.9 else 'más' if f['iso'] >= 1.15 else 'igual de' if f['iso'] >= .87 else 'menos'} lejos de tu equipo que tus compañeros")
    name, desc = ROLE_INFO[role]
    return {"rounds": int(r), "role": role, "name": name, "desc": desc, "why": why, "f": f,
            "other": [ROLE_INFO[c[0]][0] for c in sorted(cands, key=lambda c: -c[1]) if c[0] != role]}
