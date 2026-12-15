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
A, B, C, D = 1.96, 0.63, 0.81, 0.0     # ajustados el 15 dic 2026 con 699 rondas (34 partidas); ver calibrate()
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
RATING_V = 5                # versión guardada en matches.rating_v: al subirla, se recalculan todas
# Recalibración automática: los valores de arriba se ajustaron con CALIB_N partidas. Cuando hay RECALIB_EVERY
# partidas con repetición más, calibrate() vuelve a ajustar el modelo, los mapas y el jugador medio con todas,
# los guarda (ajuste «winprob_params», que manda sobre los de arriba) y se recalculan todos los ratings
CALIB_N = 34
RECALIB_EVERY = 25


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


def _solve(H, g):
    """Resuelve H·x = g (sistema pequeño, eliminación de Gauss con pivote)."""
    n = len(g)
    M = [row[:] + [g[i]] for i, row in enumerate(H)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c] / M[c][c]
                M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(n)]


def fit(rounds_all, l2=3.0, l2_map=300.0, iters=25):
    """Ajusta A, B, C, D y el término de cada mapa con las rondas (estado tras cada evento → quién ganó).
    rounds_all: [(ronda, armas, mapa)]. Regularizado hacia los valores de partida para que pocas partidas no
    den coeficientes raros; el de cada mapa, mucho más (con pocas rondas de un mapa se queda cerca de 0).
    Regresión logística por el método de Newton: unos pocos pasos, segundos aunque haya cientos de partidas.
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
    k = 4 + len(maps)
    th = prior + [0.0] * len(maps)
    pen = [l2] * 4 + [l2_map] * len(maps)
    cen = prior + [0.0] * len(maps)
    for _ in range(iters):
        g = [pen[j] * (th[j] - cen[j]) for j in range(k)]
        H = [[pen[i] if i == j else 0.0 for j in range(k)] for i in range(k)]
        for x, m, yy in zip(X, M, y):
            z = sum(th[j] * x[j] for j in range(4)) + (th[4 + m] if m >= 0 else 0.0)
            p = 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))
            e, w = p - yy, p * (1 - p)
            idx = [0, 1, 2, 3] + ([4 + m] if m >= 0 else [])
            xv = list(x) + ([1.0] if m >= 0 else [])
            for a_, xa in zip(idx, xv):
                g[a_] += e * xa
                for b_, xb in zip(idx, xv):
                    H[a_][b_] += w * xa * xb
        step = _solve(H, g)
        th = [t - d for t, d in zip(th, step)]
        if max(abs(d) for d in step) < 1e-6:
            break
    return th[:4], dict(zip(maps, th[4:])), len(X)


# ---------------------------------------------------------------- por partida
def match_swing(data):
    """Swing por jugador y ronda y la línea de tiempo de cada ronda (para el informe)."""
    weapons = data["weapons"]
    off = MAP_D.get(data.get("map"), 0.0)
    swing = defaultdict(float)
    per_round = []
    kills_eco = defaultdict(float)       # (ronda, jugador) → kills ajustadas por economía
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
                    kills_eco[(rd["n"], a)] += max(0.5, min(1.5, w))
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


def _parts(rows, n, adr):
    """Las seis piezas del rating con las rondas de un jugador. rows: [{ke, de, kast, nk, sw}] (una por ronda
    en la que estaba), n: rondas que cuentan, adr: su daño por ronda."""
    mk = defaultdict(int)
    for r in rows:
        if r["nk"]:
            mk[min(r["nk"], 5)] += 1
    return {
        "kill": sum(r["ke"] for r in rows) / n / REF["kpr"],
        "dmg": adr / REF["adr"],
        # Las muertes cuentan más si el rival iba peor armado (hasta ×1,5): en un lado de pocas rondas, morir en
        # todas podía dar una supervivencia negativa (y un rating por debajo de 0)
        "surv": max(0.0, n - sum(r["de"] for r in rows)) / n / REF["spr"],
        "kast": sum(r["kast"] for r in rows) / n / REF["kast"],
        "multi": (mk[1] + 4 * mk[2] + 9 * mk[3] + 16 * mk[4] + 25 * mk[5]) / n / REF["rmk"],
        "swing": max(0.0, 1 + SWING_K * (sum(r["sw"] for r in rows) / n - SWING_AVG)),
    }


def rating3_players(data, adr=None, side_adr=None):
    """Rating 3.0 y sus piezas para cada jugador de la partida, y también solo con sus rondas de T y de CT.
    adr: {steamid: ADR} de la demo; side_adr: {steamid: {"T": ADR, "CT": ADR}} (si no, el ADR del partido)."""
    swing, per_round, kills_eco, deaths_eco = match_swing(data)
    n = len(data["rounds"]) or 1
    rows = defaultdict(list)                 # jugador → [{ke, de, kast, nk, sw, side}]
    for rd in data["rounds"]:
        pr = next((r for r in per_round if r["n"] == rd["n"]), None)
        side = pr["side"] if pr else {}
        rsw = pr["swing"] if pr else {}
        dead = {k["v"]: k["t"] for k in rd["kills"]}
        killer_of = {k["v"]: k.get("a") for k in rd["kills"]}
        kk = defaultdict(int)
        ast = set()
        for k in rd["kills"]:
            if k.get("tk"):
                continue
            if k.get("a") and k["a"] != k["v"]:
                kk[k["a"]] += 1
            if k.get("as"):
                ast.add(k["as"])
        for s in side:
            # Tradeo (KAST): el que te mata muere en menos de 5 s a manos de un compañero tuyo
            killer = killer_of.get(s)
            avenger = killer_of.get(killer) if killer else None
            traded = (s in dead and killer in dead and 0 <= dead[killer] - dead[s] <= TRADE
                      and bool(avenger) and avenger != killer and side.get(avenger) == side.get(s))
            rows[s].append({"ke": kills_eco.get((rd["n"], s), 0.0),
                            "de": deaths_eco.get((rd["n"], s), 1.0) if s in dead else 0.0,
                            "kast": 1 if (kk[s] or s in ast or s not in dead or traded) else 0,
                            "nk": kk[s], "sw": rsw.get(s, 0.0), "side": side[s]})
    out = {}
    for s, rs in rows.items():
        a = (adr or {}).get(s)
        if a is None:                        # sin ADR de la demo: ~110 de daño por kill
            a = sum(r["nk"] for r in rs) / n * 110
        comp = _parts(rs, n, a)
        rec = {"rating": round(sum(W[k] * comp[k] for k in W), 2),
               "parts": {k: round(v, 2) for k, v in comp.items()},
               "swing": round(100 * swing.get(s, 0) / n, 2)}       # % por ronda
        for sd in ("T", "CT"):
            sub = [r for r in rs if r["side"] == sd]
            if len(sub) >= 3:
                sa = ((side_adr or {}).get(s) or {}).get(sd)
                c2 = _parts(sub, len(sub), a if sa is None else sa)
                rec["rating_" + sd.lower()] = round(sum(W[k] * c2[k] for k in W), 2)
        out[s] = rec
    return out, per_round


def apply(match_id):
    """Calcula el rating 3.0 de la partida y lo guarda (partida y jugadores). False si no hay replay."""
    from . import replay
    if not replay.available(match_id):
        return False
    data = replay.load(match_id)
    if not data or not data.get("rounds"):
        return False
    adr, side_adr = _adr(match_id)
    res, _ = rating3_players(data, adr, side_adr)
    m = db.q1("SELECT my_steamid FROM matches WHERE id=?", (match_id,))
    with db.transaction() as c:
        for s, r in res.items():
            c.execute("UPDATE match_players SET rating=?, rating_t=?, rating_ct=? WHERE match_id=? AND steamid=?",
                      (r["rating"], r.get("rating_t"), r.get("rating_ct"), match_id, s))
        me = res.get(str(m["my_steamid"])) if m else None
        if me:
            c.execute("UPDATE matches SET rating=?, rating_t=?, rating_ct=?, rating_v=?, rating_est=NULL WHERE id=?",
                      (me["rating"], me.get("rating_t"), me.get("rating_ct"), RATING_V, match_id))
        else:
            c.execute("UPDATE matches SET rating_v=? WHERE id=?", (RATING_V, match_id))
    return True


def _adr(match_id):
    """ADR de cada jugador en la partida y en cada lado (daño real de la demo)."""
    adr, side_adr = {}, {}
    for r in db.q_all("SELECT * FROM match_players WHERE match_id=?", (match_id,)):
        if r.get("adr") is not None:
            adr[r["steamid"]] = r["adr"]
        sa = {}
        for sd in ("t", "ct"):
            if r.get("dmg_" + sd) is not None and r.get("rounds_" + sd):
                sa[sd.upper()] = r["dmg_" + sd] / r["rounds_" + sd]
        if sa:
            side_adr[r["steamid"]] = sa
    return adr, side_adr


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
    adr, side_adr = _adr(match_id)
    res, per_round = rating3_players(data, adr, side_adr)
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
            "rating_t": mine.get("rating_t"), "rating_ct": mine.get("rating_ct"),
            "rounds": rounds, "moments": moments[:6], "upsets": upsets, "throws": throws,
            "players": sorted([{"name": names.get(s), "me": s == me, "rating": r["rating"], "swing": r["swing"]}
                               for s, r in res.items()], key=lambda x: -x["rating"])}


# ---------------------------------------------------------------- recalibración con tus partidas
def calibrate(save=True):
    """Vuelve a ajustar con todas las partidas con repetición: el modelo de probabilidad (A, B, C, D y cada
    mapa), cuántas rondas gana el CT sin rivales vivos con la bomba puesta y las referencias del jugador medio
    (para que 1,00 siga siendo el jugador medio de tus partidas). Con save, lo guarda y marca todas las
    partidas para recalcular su rating. Devuelve los parámetros (o None si hay menos de 10 partidas)."""
    import json
    import statistics
    from datetime import date
    from . import replay
    global A, B, C, D, MAP_D, PLANTED_NO_T, REF, SWING_AVG, SWING_K, CALIB_N
    datas = {}
    for r in db.q_all("SELECT id FROM matches WHERE demo_file IS NOT NULL ORDER BY id"):
        if replay.available(r["id"]):
            try:
                d = replay.load(r["id"])
            except Exception:
                d = None
            if d and d.get("rounds"):
                datas[r["id"]] = d
    if len(datas) < 10:
        return None
    rounds_all = [(rd, d["weapons"], d.get("map")) for d in datas.values() for rd in d["rounds"]]
    coef, maps, n_states = fit(rounds_all)
    A, B, C, D = coef
    MAP_D = maps
    won = tot = 0
    for rd, wp, mp in rounds_all:
        pts, _, _ = round_states(rd, wp, MAP_D.get(mp, 0.0))
        for pt in pts:
            ct, t, _, _, pl = pt["st"]
            if ct and not t and pl and pt["p"] > 0:
                tot += 1
                won += rd.get("winner") == "CT"
                break
    if tot >= 10:
        PLANTED_NO_T = round(won / tot, 2)
    # Referencias: con REF = 1 cada pieza da el valor bruto; la media de todos los jugadores es la referencia
    REF = {k: 1.0 for k in REF}
    SWING_AVG, k_old, SWING_K = 0.0, SWING_K, 1.0
    raw = defaultdict(list)
    try:
        for mid, data in datas.items():
            adr, side_adr = _adr(mid)
            res, _ = rating3_players(data, adr, side_adr)
            for s, r in res.items():
                for k, v in r["parts"].items():
                    raw[k].append(v)
                raw["swing_r"].append(r["swing"] / 100)
    finally:
        SWING_K = k_old
    REF = {"kpr": round(statistics.mean(raw["kill"]), 4), "adr": round(statistics.mean(raw["dmg"]), 2),
           "spr": round(statistics.mean(raw["surv"]), 4), "kast": round(statistics.mean(raw["kast"]), 4),
           "rmk": round(statistics.mean(raw["multi"]), 4)}
    SWING_AVG = round(statistics.mean(raw["swing_r"]), 5)
    CALIB_N = len(datas)
    params = {"coef": [round(x, 3) for x in coef], "map_d": {k: round(v, 3) for k, v in maps.items()},
              "planted_no_t": PLANTED_NO_T, "ref": REF, "swing_avg": SWING_AVG, "n": CALIB_N,
              "rounds": len(rounds_all), "states": n_states, "players": len(raw["kill"]), "at": date.today().isoformat()}
    if save:
        db.set_setting("winprob_params", json.dumps(params))
        db.ex("UPDATE matches SET rating_v=NULL WHERE demo_file IS NOT NULL")   # backfill() los recalcula
    return params


def maybe_recalibrate():
    """Recalibra si ya hay RECALIB_EVERY partidas con repetición más que en la última calibración."""
    from . import replay
    n = sum(1 for r in db.q_all("SELECT id FROM matches WHERE demo_file IS NOT NULL") if replay.available(r["id"]))
    if n < CALIB_N + RECALIB_EVERY:
        return None
    p = calibrate()
    if p:
        print(f"[rating 3.0] recalibrado con {p['n']} partidas ({p['rounds']} rondas, {p['players']} jugadores)")
    return p


def _load_params():
    """Los valores de la última recalibración (si la hubo) mandan sobre los escritos arriba."""
    import json
    global A, B, C, D, MAP_D, PLANTED_NO_T, REF, SWING_AVG, CALIB_N
    try:
        raw = db.get_setting("winprob_params")
        if raw:
            p = json.loads(raw)
            A, B, C, D = p["coef"]
            MAP_D, PLANTED_NO_T, REF = p["map_d"], p["planted_no_t"], p["ref"]
            SWING_AVG, CALIB_N = p["swing_avg"], p["n"]
    except Exception as e:
        print("[rating 3.0] parámetros guardados no válidos:", e)


_load_params()
