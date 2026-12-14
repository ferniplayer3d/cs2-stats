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

Cada mapa tiene su propio término D (unos mapas favorecen al CT más que otros: HLTV usa probabilidades
propias de cada mapa desde octubre de 2026). Con la bomba plantada, cuando ya no da tiempo a desactivarla
(menos de 10 s, o de 5 s si algún CT vivo lleva kit) la ronda está perdida para el CT.

Rating 3.0: HLTV no publica la fórmula. Este usa sus mismas seis piezas, cada una comparada con un jugador
medio (1,00 = medio de tus partidas), con los ajustes que HLTV ha explicado:
- Kills ajustadas por economía: matar a alguien mucho peor equipado cuenta menos (unos 0,5 a un rival con la
  pistola inicial) y a alguien mejor equipado, más.
- Daño (ADR).
- Supervivencia, según lo difícil del duelo: morir contra alguien mucho mejor equipado cuenta menos.
- KAST (la asistencia exige más de 40 de daño o un cegado: lo marca CS2 en la demo).
- Rondas con varias kills.
- Round Swing: cuánto cambian tus acciones la probabilidad de que tu equipo gane la ronda. Es de suma cero
  (lo que gana el que mata lo pierde la víctima); el mérito se reparte con quien asiste y con el compañero
  al que intercambias; ninguna baja resta swing al que la hace y las bajas con la bomba ya imposible de
  desactivar no suman.
Pesos: tras el reequilibrio de HLTV (oct 2025) las kills pesan más y Round Swing, KAST y multikills menos;
daño y supervivencia quedan como en el reparto igualado del principio.
"""
import math
from collections import defaultdict

from . import db

TICKRATE = 64
TRADE = 5 * TICKRATE
BUY = 6 * TICKRATE          # el equipo se mira 6 s después de acabar el tiempo de compra

# Coeficientes del modelo (ver fit())
A, B, C, D = 1.96, 0.63, 0.81, 0.0     # ajustados el 15 dic 2026 con 699 rondas (34 partidas)
PLANTED_NO_T = 0.94         # CT sin rivales vivos y con la bomba puesta aún desactivable: ganó 73 de 78
# Término propio de cada mapa (se suma a D; positivo = favorece al CT). Ajustado con fuerte regularización:
# con unas decenas de rondas por mapa se queda cerca de 0
MAP_D = {"de_mirage": 0.11, "de_cache": 0.05, "de_dust2": 0.01, "de_nuke": -0.01, "de_ancient": -0.01,
         "de_cbble": -0.02, "de_inferno": -0.05, "de_anubis": -0.07}
BOMB_TIME = 41 * TICKRATE   # de «plantada» a «explota» en tus demos (temporizador de 40 s y el aviso final)
DEFUSE, DEFUSE_KIT = 10 * TICKRATE, 5 * TICKRATE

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
# (medias de los 339 jugadores de tus 34 partidas con demo, 15 dic 2026; kpr y spr ya ajustadas por economía)
REF = {"kpr": 0.685, "adr": 78.4, "spr": 0.235, "kast": 0.695, "rmk": 1.33}
SWING_AVG = 0.0055          # swing medio por ronda (casi 0: las bajas son de suma cero; queda plantar y desactivar)
W = {"kill": 0.24, "dmg": 0.17, "surv": 0.17, "kast": 0.14, "multi": 0.14, "swing": 0.14}
SWING_K = 8.0               # +1 % de probabilidad por ronda de media → +0,08 en esa pieza
ASSIST_SHARE = 0.2          # parte del swing de una baja para el que asiste (más de 40 de daño o un cegado)
TRADE_SHARE = 0.25          # parte del swing de un intercambio para el compañero al que vengas
RATING_V = 4                # versión guardada en matches.rating_v: al subirla, se recalculan todas


def p_ct(ct, t, eq_ct, eq_t, planted, coef=None, off=0.0):
    a, b, c, d = coef or (A, B, C, D)
    d += off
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


def _flag(pl, rd, t, bit):
    f = pl.get("f")
    if not f:
        return False
    return bool(f[max(0, min(len(f) - 1, (t - rd["start"]) // rd["step"]))] & bit)


def no_defuse_tick(rd):
    """Tick desde el que la bomba ya no se puede desactivar (o None): menos de 10 s para que explote, o de
    5 s si algún CT vivo lleva kit. Si al final la desactivaron, None."""
    bomb = rd.get("bomb") or []
    plant = next((b["t"] for b in bomb if b["k"] == "plant"), None)
    if plant is None or any(b["k"] == "defuse" for b in bomb):
        return None
    boom = next((b["t"] for b in bomb if b["k"] == "explode"), plant + BOMB_TIME)
    t = boom - DEFUSE
    kit = any(pl.get("side") == "CT" and _flag(pl, rd, t, 1) and _flag(pl, rd, t, 4) for pl in rd["players"])
    if kit:
        t = boom - DEFUSE_KIT
    return t if plant < t <= rd["end_tick"] else None


def round_states(rd, weapons, off=0.0):
    """Línea de tiempo de una ronda: [{t, p (CT gana), ev}] y datos de cada jugador de la ronda.
    off: término propio del mapa (MAP_D)."""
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
    lost = False        # bomba que ya no da tiempo a desactivar

    def state():
        ct = [s for s in alive if side[s] == "CT"]
        t = [s for s in alive if side[s] == "T"]
        avg = lambda xs: sum(eq[s] for s in xs) / len(xs) if xs else 0   # noqa: E731
        return len(ct), len(t), avg(ct), avg(t), planted

    evs = [("kill", k["t"], k) for k in rd["kills"] if k["t"] >= rd["freeze_end"] and k["t"] <= rd["end_tick"]]
    evs += [(b["k"], b["t"], b) for b in rd["bomb"] if b["k"] in ("plant", "defuse", "explode")
            and rd["freeze_end"] <= b["t"] <= rd["end_tick"]]
    tu = no_defuse_tick(rd)
    if tu is not None:
        evs.append(("nodefuse", tu, {}))
    evs.sort(key=lambda e: e[1])
    st = state()
    pts = [{"t": rd["freeze_end"], "p": p_ct(*st, off=off), "st": st, "ev": None}]
    for kind, t, e in evs:
        if kind == "kill":
            if e["v"] not in alive:
                continue
            alive.discard(e["v"])
        elif kind == "plant":
            planted = 1
        elif kind == "nodefuse":
            if not any(side[s] == "CT" for s in alive):
                continue        # ya no quedaba ningún CT: no cambia nada
            lost = True
        st = state()
        p = p_ct(*st, off=off)
        if kind == "defuse":
            p = 1.0
        elif kind == "explode" or lost:
            p = 0.0
        pts.append({"t": t, "p": p, "st": st, "ev": (kind, e)})
    return pts, side, eq


def fit(rounds_all, l2=3.0, l2_map=300.0, steps=4000, lr=0.05):
    """Ajusta A, B, C, D y el término de cada mapa con las rondas (estado tras cada evento → quién ganó).
    rounds_all: [(ronda, armas, mapa)]. Regularizado hacia los valores de partida para que pocas partidas no
    den coeficientes raros; el de cada mapa, mucho más (con pocas rondas de un mapa se queda cerca de 0).
    Devuelve ([A, B, C, D], {mapa: término}, nº de estados)."""
    X, M, y = [], [], []
    maps = sorted({m for _, _, m in rounds_all if m})
    for rd, weapons, mp in rounds_all:
        if rd.get("winner") not in ("CT", "T"):
            continue
        pts, _, _ = round_states(rd, weapons)
        for pt in pts:
            ct, t, ec, et, pl = pt["st"]
            if ct and t and not (pt["ev"] and pt["ev"][0] == "nodefuse"):
                X.append(((ct - t) / math.sqrt((ct + t) / 2), math.log((ec + 500) / (et + 500)), -pl, 1.0))
                M.append(maps.index(mp) if mp in maps else -1)
                y.append(1.0 if rd["winner"] == "CT" else 0.0)
    prior = [1.9, 0.9, 0.9, 0.0]
    w = list(prior)
    off = [0.0] * len(maps)
    n = len(X)
    for _ in range(steps):
        g = [0.0] * 4
        gm = [0.0] * len(maps)
        for x, m, yy in zip(X, M, y):
            z = sum(a * b for a, b in zip(w, x)) + (off[m] if m >= 0 else 0)
            e = 1 / (1 + math.exp(-z)) - yy
            for j in range(4):
                g[j] += e * x[j]
            if m >= 0:
                gm[m] += e
        for j in range(4):
            w[j] -= lr * (g[j] / n + l2 * (w[j] - prior[j]) / n)
        for j in range(len(maps)):
            off[j] -= lr * (gm[j] / n + l2_map * off[j] / n)
    return w, dict(zip(maps, off)), n


# ---------------------------------------------------------------- por partida
def match_swing(data):
    """Swing por jugador y ronda y la línea de tiempo de cada ronda (para el informe)."""
    weapons = data["weapons"]
    off = MAP_D.get(data.get("map"), 0.0)
    swing = defaultdict(float)
    per_round = []
    kills_eco = defaultdict(float)
    deaths_eco = {}          # (ronda, víctima) → cuánto cuenta su muerte (menos si el rival iba mejor equipado)
    for rd in data["rounds"]:
        pts, side, eq = round_states(rd, weapons, off)
        rsw = defaultdict(float)
        timeline = []
        killed_by = {}       # víctima → (quién la mató, tick): para los intercambios
        for prev, pt in zip(pts, pts[1:]):
            kind, e = pt["ev"]
            d_ct = pt["p"] - prev["p"]
            who = []

            def give(s, v):
                if s and abs(v) > 1e-12:
                    rsw[s] += v
                    who.append([s, v])
            if kind == "kill":
                a, v, asst = e.get("a"), e["v"], e.get("as")
                vs = side.get(v)
                d_v = d_ct if vs == "CT" else -d_ct          # para el equipo de la víctima (negativo)
                if a and a != v and side.get(a) and side.get(a) != vs:
                    # Suma cero: lo que gana el equipo del que mata lo pierde la víctima. Ninguna baja resta
                    # swing al que la hace (con la bomba ya imposible de desactivar, el cambio es 0)
                    gain = max(0.0, -d_v)
                    sh_as = ASSIST_SHARE if asst and asst != a and side.get(asst) == side.get(a) else 0.0
                    # ¿Intercambio? La víctima acababa de matar a un compañero del que mata: parte del mérito
                    # es de ese compañero (hizo que el rival se descubriera)
                    mate = next((x for x, (k, tk) in killed_by.items() if k == v and side.get(x) == side.get(a)
                                 and 0 <= pt["t"] - tk <= TRADE), None)
                    sh_tr = TRADE_SHARE if mate else 0.0
                    give(a, gain * (1 - sh_as - sh_tr))
                    if sh_as:
                        give(asst, gain * sh_as)
                    if sh_tr:
                        give(mate, gain * sh_tr)
                    give(v, -gain)
                    w = ((eq.get(v, 0) + 1000) / (eq.get(a, 0) + 1000)) ** 0.5
                    kills_eco[a] += max(0.5, min(1.5, w))
                    deaths_eco[(rd["n"], v)] = max(0.5, min(1.5, 1 / w))
                elif a and a != v and side.get(a) == vs:     # baja a un compañero: la paga el que la hace
                    give(a, d_v)
                else:                                        # caída, bomba, suicidio
                    give(v, d_v)
                killed_by[v] = (a, pt["t"])
            elif kind in ("plant", "defuse"):
                give(e.get("p"), -d_ct if kind == "plant" else d_ct)
            timeline.append({"t": pt["t"], "p": pt["p"], "k": kind, "a": e.get("a") if kind == "kill" else e.get("p"),
                             "v": e.get("v") if kind == "kill" else None, "w": e.get("w") if kind == "kill" else None,
                             "who": who})
        for s, v in rsw.items():
            swing[s] += v
        per_round.append({"n": rd["n"], "winner": rd.get("winner"), "start": rd["freeze_end"], "end": rd["end_tick"],
                          "p0": pts[0]["p"], "eq": {s: eq[s] for s in eq}, "side": side, "swing": dict(rsw),
                          "timeline": timeline})
    return swing, per_round, kills_eco, deaths_eco


def rating3_players(data, adr=None):
    """Rating 3.0 y sus piezas para cada jugador de la partida. adr: {steamid: ADR} de la demo."""
    swing, per_round, kills_eco, deaths_eco = match_swing(data)
    n = len(data["rounds"]) or 1
    st = defaultdict(lambda: {"k": 0, "d": 0.0, "kast": 0, "mk": defaultdict(int)})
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
                x["d"] += deaths_eco.get((rd["n"], s), 1.0)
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
            c.execute("UPDATE matches SET rating=?, rating_v=? WHERE id=?", (me["rating"], RATING_V, match_id))
        else:
            c.execute("UPDATE matches SET rating_v=? WHERE id=?", (RATING_V, match_id))
    return True


def backfill():
    """Pasa al rating 3.0 actual las partidas con demo que tienen el 1.0 o una versión anterior del 3.0."""
    n = 0
    for r in db.q("SELECT id FROM matches WHERE demo_file IS NOT NULL AND COALESCE(rating_v, 1) < ?", (RATING_V,)):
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
