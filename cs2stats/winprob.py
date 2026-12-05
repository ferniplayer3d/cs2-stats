"""Probabilidad de ganar la ronda en cada momento y rating 3.0 (aproximado al de HLTV).

Se calcula con la repetición 2D guardada de cada partida (data/replays/<id>.json.gz), que tiene por ronda
los jugadores (lado, vida, blindaje, inventario), las kills y la bomba.

Modelo (logístico, en contra del bando CT):
    logit P(CT gana) = A·(CT vivos − T vivos)/√(vivos/2) + B·ln((equipo CT + 500)/(equipo T + 500))
                       − C·bomba plantada + D
con «equipo» = valor medio del equipo (armas, blindaje, kit) de los que siguen vivos, tomado al acabar el
tiempo de compra. Sin jugadores de un bando la ronda está decidida (o casi: con la bomba plantada y sin T
vivos, los CT aún tienen que desactivarla). Los coeficientes se ajustaron con las rondas de tus demos
(fit() abajo) partiendo de valores razonables, para que no se vayan con pocas partidas.

Rating 3.0: HLTV no publica la fórmula. Este usa sus mismas piezas, cada una comparada con un jugador medio
(1,00 = medio): kills ajustadas por economía (matar a alguien con mucho peor equipo cuenta menos), daño
(ADR), supervivencia, KAST, rondas con varias kills y «round swing» (cuánto cambia cada acción tuya la
probabilidad de que tu equipo gane la ronda, según el modelo de arriba).
"""
import math
from collections import defaultdict

from . import db

TICKRATE = 64
TRADE = 5 * TICKRATE
BUY = 6 * TICKRATE          # el equipo se mira 6 s después de acabar el tiempo de compra

# Coeficientes del modelo (ver fit())
A, B, C, D = 1.97, 0.53, 0.91, -0.02   # ajustados el 5 dic 2026 con 384 rondas (19 partidas)
PLANTED_NO_T = 0.86         # CT sin rivales vivos pero con la bomba puesta: aún tiene que desactivarla

PRICE = {
    "glock": 200, "usp_silencer": 200, "hkp2000": 200, "p250": 300, "elite": 300, "fiveseven": 500, "tec9": 500,
    "cz75a": 500, "deagle": 700, "revolver": 600, "mac10": 1050, "mp9": 1250, "mp7": 1500, "mp5sd": 1500,
    "ump45": 1200, "p90": 2350, "bizon": 1400, "nova": 1050, "xm1014": 2000, "mag7": 1300, "sawedoff": 1100,
    "m249": 5200, "negev": 1700, "galilar": 1800, "famas": 2050, "ak47": 2700, "m4a1": 2900, "m4a1_silencer": 2900,
    "sg556": 3000, "aug": 3300, "ssg08": 1700, "awp": 4750, "g3sg1": 5000, "scar20": 5000,
    "flashbang": 200, "smokegrenade": 300, "hegrenade": 300, "molotov": 400, "incgrenade": 500, "decoy": 50,
    "taser": 200,
}

# Rating 3.0: referencias de un jugador medio y peso de cada pieza
# (medias de los 190 jugadores de tus 19 partidas con demo, 5 dic 2026)
REF = {"kpr": 0.69, "adr": 79.0, "spr": 0.275, "kast": 0.70, "rmk": 1.35}
SWING_AVG = 0.016           # swing medio por ronda (sale positivo: las muertes intercambiadas solo restan la mitad)
W = {"kill": 0.22, "dmg": 0.18, "surv": 0.10, "kast": 0.12, "multi": 0.10, "swing": 0.28}
SWING_K = 8.0               # +1 % de probabilidad por ronda de media → +0,08 en esa pieza


def p_ct(ct, t, eq_ct, eq_t, planted, coef=None):
    a, b, c, d = coef or (A, B, C, D)
    if t <= 0 and ct <= 0:
        return 0.5
    if ct <= 0:
        return 0.0
    if t <= 0:
        return PLANTED_NO_T if planted else 1.0
    x = a * (ct - t) / math.sqrt((ct + t) / 2) + b * math.log((eq_ct + 500) / (eq_t + 500)) - c * planted + d
    return 1 / (1 + math.exp(-x))


def _equip(pl, weapons, rd):
    """Valor del equipo del jugador al acabar la compra."""
    target = rd["freeze_end"] + BUY
    inv = None
    for t, items in pl.get("inv") or []:
        if t <= target or inv is None:
            inv = items
        else:
            break
    v = sum(PRICE.get(weapons[i], 0) for i in (inv or []) if 0 <= i < len(weapons))
    i = max(0, min(len(pl["a"]) - 1, (target - rd["start"]) // rd["step"])) if pl.get("a") else None
    if i is not None:
        if pl["a"][i] > 0:
            v += 1000 if pl["f"][i] & 2 else 650
        if pl["f"][i] & 4:
            v += 400
    return v


def round_states(rd, weapons):
    """Línea de tiempo de una ronda: [{t, p (CT gana), ev}] y datos de cada jugador de la ronda."""
    side, eq = {}, {}
    i0 = max(0, (rd["freeze_end"] - rd["start"]) // rd["step"])
    for pl in rd["players"]:
        if pl.get("side") not in ("CT", "T"):
            continue
        alive0 = pl["f"][min(i0, len(pl["f"]) - 1)] & 1 if pl.get("f") else 1
        if not alive0:
            continue
        side[pl["id"]] = pl["side"]
        eq[pl["id"]] = _equip(pl, weapons, rd)
    alive = set(side)
    planted = 0

    def state():
        ct = [s for s in alive if side[s] == "CT"]
        t = [s for s in alive if side[s] == "T"]
        avg = lambda xs: sum(eq[s] for s in xs) / len(xs) if xs else 0   # noqa: E731
        return len(ct), len(t), avg(ct), avg(t), planted

    evs = [("kill", k["t"], k) for k in rd["kills"] if k["t"] >= rd["freeze_end"] and k["t"] <= rd["end_tick"]]
    evs += [(b["k"], b["t"], b) for b in rd["bomb"] if b["k"] in ("plant", "defuse", "explode")
            and rd["freeze_end"] <= b["t"] <= rd["end_tick"]]
    evs.sort(key=lambda e: e[1])
    st = state()
    pts = [{"t": rd["freeze_end"], "p": p_ct(*st), "st": st, "ev": None}]
    for kind, t, e in evs:
        if kind == "kill":
            if e["v"] not in alive:
                continue
            alive.discard(e["v"])
        elif kind == "plant":
            planted = 1
        st = state()
        p = p_ct(*st)
        if kind == "defuse":
            p = 1.0
        elif kind == "explode":
            p = 0.0
        pts.append({"t": t, "p": p, "st": st, "ev": (kind, e)})
    return pts, side, eq


def fit(rounds_all, l2=3.0, steps=4000, lr=0.05):
    """Ajusta A, B, C, D con las rondas (estado tras cada evento → quién ganó). Regularizado hacia los
    valores de partida para que pocas partidas no den coeficientes raros."""
    X, y = [], []
    for rd, weapons in rounds_all:
        if rd.get("winner") not in ("CT", "T"):
            continue
        pts, _, _ = round_states(rd, weapons)
        for pt in pts:
            ct, t, ec, et, pl = pt["st"]
            if ct and t:
                X.append(((ct - t) / math.sqrt((ct + t) / 2), math.log((ec + 500) / (et + 500)), -pl, 1.0))
                y.append(1.0 if rd["winner"] == "CT" else 0.0)
    prior = [1.9, 0.9, 0.9, 0.0]
    w = list(prior)
    n = len(X)
    for _ in range(steps):
        g = [0.0] * 4
        for x, yy in zip(X, y):
            z = sum(a * b for a, b in zip(w, x))
            e = 1 / (1 + math.exp(-z)) - yy
            for j in range(4):
                g[j] += e * x[j]
        for j in range(4):
            w[j] -= lr * (g[j] / n + l2 * (w[j] - prior[j]) / n)
    return w, n


# ---------------------------------------------------------------- por partida
def match_swing(data):
    """Swing por jugador y ronda y la línea de tiempo de cada ronda (para el informe)."""
    weapons = data["weapons"]
    swing = defaultdict(float)
    per_round = []
    kills_eco = defaultdict(float)
    for rd in data["rounds"]:
        pts, side, eq = round_states(rd, weapons)
        deaths = {pt["ev"][1]["v"]: pt["t"] for pt in pts if pt["ev"] and pt["ev"][0] == "kill"}
        killers = defaultdict(list)
        for pt in pts:
            if pt["ev"] and pt["ev"][0] == "kill" and pt["ev"][1].get("a"):
                killers[pt["ev"][1]["a"]].append(pt["t"])
        rsw = defaultdict(float)
        timeline = []
        for prev, pt in zip(pts, pts[1:]):
            kind, e = pt["ev"]
            d_ct = pt["p"] - prev["p"]
            who = []
            if kind == "kill":
                a, v, asst = e.get("a"), e["v"], e.get("as")
                vs = side.get(v)
                d_v = d_ct if vs == "CT" else -d_ct          # para el equipo de la víctima (negativo)
                if a and a != v and side.get(a) and side.get(a) != vs:
                    gain = -d_v
                    share = 0.8 if asst and side.get(asst) == side.get(a) else 1.0
                    rsw[a] += gain * share
                    who.append([a, gain * share])
                    if share < 1:
                        rsw[asst] += gain * (1 - share)
                        who.append([asst, gain * (1 - share)])
                    w = ((eq.get(v, 0) + 1000) / (eq.get(a, 0) + 1000)) ** 0.5
                    kills_eco[a] += max(0.5, min(1.5, w))
                elif a and a != v and side.get(a) == vs:     # bajas a un compañero
                    rsw[a] += d_v
                    who.append([a, d_v])
                # la víctima pierde lo que costó su muerte; la mitad si la vengaron enseguida
                traded = any(0 <= t - pt["t"] <= TRADE for t in deaths_of(a, deaths))
                loss = d_v * (0.5 if traded else 1.0)
                rsw[v] += loss
                who.append([v, loss])
            elif kind in ("plant", "defuse"):
                gain = -d_ct if kind == "plant" else d_ct
                if e.get("p"):
                    rsw[e["p"]] += gain
                    who.append([e["p"], gain])
            timeline.append({"t": pt["t"], "p": pt["p"], "k": kind, "a": e.get("a") if kind == "kill" else e.get("p"),
                             "v": e.get("v") if kind == "kill" else None, "w": e.get("w") if kind == "kill" else None,
                             "who": who})
        for s, v in rsw.items():
            swing[s] += v
        per_round.append({"n": rd["n"], "winner": rd.get("winner"), "start": rd["freeze_end"], "end": rd["end_tick"],
                          "p0": pts[0]["p"], "eq": {s: eq[s] for s in eq}, "side": side, "swing": dict(rsw),
                          "timeline": timeline})
    return swing, per_round, kills_eco


def deaths_of(sid, deaths):
    t = deaths.get(sid) if sid else None
    return [t] if t is not None else []


def rating3_players(data, adr=None):
    """Rating 3.0 y sus piezas para cada jugador de la partida. adr: {steamid: ADR} de la demo."""
    swing, per_round, kills_eco = match_swing(data)
    n = len(data["rounds"]) or 1
    st = defaultdict(lambda: {"k": 0, "d": 0, "kast": 0, "mk": defaultdict(int)})
    for rd in data["rounds"]:
        pr = next((r for r in per_round if r["n"] == rd["n"]), None)
        side = pr["side"] if pr else {}
        kills = [k for k in rd["kills"] if not k.get("tk")]
        dead = {k["v"]: k["t"] for k in rd["kills"]}
        kk = defaultdict(int)
        ast = set()
        for k in kills:
            if k.get("a") and k["a"] != k["v"]:
                kk[k["a"]] += 1
            if k.get("as"):
                ast.add(k["as"])
        for s in side:
            x = st[s]
            x["k"] += kk[s]
            if s in dead:
                x["d"] += 1
            if kk[s]:
                x["mk"][min(kk[s], 5)] += 1
            killer = next((k.get("a") for k in rd["kills"] if k["v"] == s), None)
            traded = s in dead and killer in dead and 0 <= dead[killer] - dead[s] <= TRADE
            if kk[s] or s in ast or s not in dead or traded:
                x["kast"] += 1
    out = {}
    for s, x in st.items():
        mk = x["mk"]
        comp = {
            "kill": kills_eco.get(s, 0) / n / REF["kpr"],
            "dmg": (adr or {}).get(s, x["k"] / n * 110) / REF["adr"],     # sin ADR de la demo: ~110 de daño por kill
            "surv": (n - x["d"]) / n / REF["spr"] if n else 0,
            "kast": x["kast"] / n / REF["kast"],
            "multi": (mk[1] + 4 * mk[2] + 9 * mk[3] + 16 * mk[4] + 25 * mk[5]) / n / REF["rmk"],
            "swing": max(0.0, 1 + SWING_K * (swing.get(s, 0) / n - SWING_AVG)),
        }
        out[s] = {"rating": round(sum(W[k] * comp[k] for k in W), 2),
                  "parts": {k: round(v, 2) for k, v in comp.items()},
                  "swing": round(100 * swing.get(s, 0) / n, 2)}       # % por ronda
    return out, per_round


def apply(match_id):
    """Calcula el rating 3.0 de la partida y lo guarda (partida y jugadores). False si no hay replay."""
    from . import replay
    if not replay.available(match_id):
        return False
    data = replay.load(match_id)
    if not data or not data.get("rounds"):
        return False
    adr = {r["steamid"]: r["adr"] for r in db.q("SELECT steamid, adr FROM match_players WHERE match_id=?", (match_id,))
           if r["adr"] is not None}
    res, _ = rating3_players(data, adr)
    m = db.q1("SELECT my_steamid FROM matches WHERE id=?", (match_id,))
    with db.transaction() as c:
        for s, r in res.items():
            c.execute("UPDATE match_players SET rating=? WHERE match_id=? AND steamid=?", (r["rating"], match_id, s))
        me = res.get(str(m["my_steamid"])) if m else None
        if me:
            c.execute("UPDATE matches SET rating=?, rating_v=3 WHERE id=?", (me["rating"], match_id))
        else:
            c.execute("UPDATE matches SET rating_v=3 WHERE id=?", (match_id,))
    return True


def backfill():
    """Pasa al rating 3.0 las partidas con demo que aún tienen el 1.0."""
    n = 0
    for r in db.q("SELECT id FROM matches WHERE demo_file IS NOT NULL AND COALESCE(rating_v, 1) < 3"):
        try:
            n += bool(apply(r["id"]))
        except Exception as e:
            print("[rating 3.0]", r["id"], e)
    return n


def report(match_id):
    """Para el informe post-partida: probabilidad de que gane TU equipo en cada ronda y tus momentos clave."""
    from . import replay
    if not replay.available(match_id):
        return None
    data = replay.load(match_id)
    me = str(data.get("me") or "")
    names = {}
    for rd in data["rounds"]:
        for pl in rd["players"]:
            names[pl["id"]] = pl.get("name")
    adr = {r["steamid"]: r["adr"] for r in db.q("SELECT steamid, adr FROM match_players WHERE match_id=?", (match_id,))
           if r["adr"] is not None}
    res, per_round = rating3_players(data, adr)
    rounds, moments = [], []
    for pr in per_round:
        my = pr["side"].get(me)
        if not my:
            my = next((pl["side"] for rd in data["rounds"] if rd["n"] == pr["n"] for pl in rd["players"] if pl["id"] == me), None)
        mine = (lambda p: p if my == "CT" else 1 - p) if my else (lambda p: p)
        pts = [{"s": 0, "p": round(100 * mine(pr["p0"]), 1)}]
        for e in pr["timeline"]:
            pts.append({"s": round((e["t"] - pr["start"]) / TICKRATE, 1), "p": round(100 * mine(e["p"]), 1), "k": e["k"],
                        "a": names.get(e["a"]) if e["a"] else None, "v": names.get(e["v"]) if e["v"] else None,
                        "w": e["w"], "me": e["a"] == me or e["v"] == me,
                        "mine": bool(e["a"]) and pr["side"].get(e["a"]) == my,
                        "d": round(100 * next((x[1] for x in e["who"] if x[0] == me), 0), 1)})
            dm = next((x[1] for x in e["who"] if x[0] == me), 0)
            if abs(dm) >= 0.08:
                moments.append({"round": pr["n"], "s": pts[-1]["s"], "d": round(100 * dm, 1), "k": e["k"],
                                "a": names.get(e["a"]) if e["a"] else None, "v": names.get(e["v"]) if e["v"] else None,
                                "w": e["w"], "tick": e["t"]})
        eq = pr["eq"]
        side_eq = lambda sd: round(sum(v for s, v in eq.items() if pr["side"].get(s) == sd) / max(1, sum(1 for s in eq if pr["side"].get(s) == sd)))  # noqa: E731
        enemy = "T" if my == "CT" else "CT"
        rounds.append({"n": pr["n"], "side": my, "won": (pr["winner"] == my) if my else None, "p0": pts[0]["p"],
                       "points": pts, "my_swing": round(100 * pr["swing"].get(me, 0), 1),
                       "dur": round((pr["end"] - pr["start"]) / TICKRATE, 1),
                       "eq": {"mine": side_eq(my), "enemy": side_eq(enemy)} if my else None})
    moments.sort(key=lambda x: -abs(x["d"]))
    mine = res.get(me) or {}
    # ¿Ganaste rondas que el modelo daba por perdidas (y al revés)?
    upsets = [r["n"] for r in rounds if r["won"] and min(x["p"] for x in r["points"]) <= 15]
    throws = [r["n"] for r in rounds if r["won"] is False and max(x["p"] for x in r["points"]) >= 85]
    return {"rating": mine.get("rating"), "parts": mine.get("parts"), "swing": mine.get("swing"),
            "rounds": rounds, "moments": moments[:6], "upsets": upsets, "throws": throws,
            "players": sorted([{"name": names.get(s), "me": s == me, "rating": r["rating"], "swing": r["swing"]}
                               for s, r in res.items()], key=lambda x: -x["rating"])}
