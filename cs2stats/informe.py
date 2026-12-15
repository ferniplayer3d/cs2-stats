"""Informe post-partida, al estilo de los de Leetify, Scope.gg, Refrag y HLTV.

1. Métricas de los 10 jugadores de cada partida, sacadas de la repetición 2D (posición de cada jugador
   cada pocos ticks, disparos, cegados, granadas e inventario):
   - Intercambios con las definiciones de Leetify. Una baja de un compañero es una «ocasión de
     intercambio» para cada compañero vivo a menos de NEAR unidades. Si disparó en los 5 s siguientes es
     un «intento», y si mató al que lo hizo, un «éxito». Las muertes propias se miran igual (¿había
     alguien cerca para devolverla?, ¿lo intentó?, ¿la devolvió?). Las muertes sin nadie cerca son
     «aisladas».
   - Flashes como en Leetify: rivales y compañeros cegados más de 1,1 s (menos es «medio ciego») y
     flashes que acaban en baja (el rival muere mientras sigue ciego).
   - Valor de las granadas sin usar al morir, duelos iniciales, clutches, multikills y la puntería que
     ya mide heat.py.
   Se guardan en match_report (una fila por partida) para no releer las repeticiones cada vez.

2. El informe compara cada métrica de tu partida con tres referencias:
   - tu media de las partidas anteriores;
   - los otros 9 jugadores de la partida;
   - los jugadores de tu nivel de Premier (percentil, como hace Refrag por rango).
   Los consejos solo salen cuando algo va peor que tu media y que tu nivel, y llevan las rondas
   concretas para verlas en la Replay. Así no se repite el mismo consejo en todas las partidas.
"""
import bisect
import json
import math
import statistics
import threading
from collections import defaultdict
from pathlib import Path

from . import db

VERSION = 4
TICK = 64
TRADE = 5 * TICK          # ventana de intercambio (como el resto de la app)
NEAR = 1000               # unidades del juego (~25 m): a esa distancia un compañero puede devolver la baja
BLIND_MIN = 1.1           # s: por debajo, «medio ciego» (Leetify)
NADE_COST = {"flashbang": 200, "smokegrenade": 300, "hegrenade": 300, "molotov": 400, "incgrenade": 500, "decoy": 50}
HIST_N = 30               # partidas anteriores para «tu media»
MIN_POOL = 40             # jugadores medidos en tu franja de Premier para usarla (si no, todos)

_lock = threading.Lock()


def _ensure_table():
    db.ex("CREATE TABLE IF NOT EXISTS match_report (match_id INTEGER PRIMARY KEY, version INTEGER, stamp REAL, data TEXT)")


# ================================================================ métricas de una partida
def _new():
    return defaultdict(float)


def compute(match_id):
    """Métricas de los 10 jugadores de una partida (None si no hay repetición)."""
    from . import replay, winprob
    if not replay.available(match_id):
        return None
    data = replay.load(match_id)
    m = (db.q_all("SELECT id, my_steamid, map FROM matches WHERE id=?", (match_id,)) or [None])[0]
    if not m:
        return None
    me = str(m["my_steamid"])
    mp = {str(r["steamid"]): r for r in db.q_all("SELECT * FROM match_players WHERE match_id=?", (match_id,))}
    sp = db.with_spatial(db.q_all("""SELECT m.id, s.version AS sver FROM matches m JOIN match_spatial s
                                     ON s.match_id = m.id WHERE m.id=?""", (match_id,)), source=None)
    spatial = sp[0]["data"] if sp else {}
    scale = spatial.get("scale") or _scale(data["map"])
    weapons = data["weapons"]
    P = defaultdict(_new)
    names, team_of = {}, {}
    ev = {"deaths": [], "chances": [], "flashes": [], "clutches": [], "openings": [], "multi": []}

    for rd in data["rounds"]:
        pls = {p["id"]: p for p in rd["players"] if p.get("side") in ("CT", "T") and p.get("id")}
        side = {s: p["side"] for s, p in pls.items()}
        for s, p in pls.items():
            names[s] = p.get("name") or names.get(s)
            team_of[s] = side[s]
        start = {s for s, p in pls.items() if _alive(p, rd, rd["freeze_end"])}
        for s in start:
            P[s]["rounds"] += 1
            P[s]["rounds_" + side[s]] += 1
        shots = defaultdict(list)
        for x in rd.get("shots") or []:
            shots[x["p"]].append(x["t"])
        for v in shots.values():
            v.sort()
        kills = sorted(rd.get("kills") or [], key=lambda k: k["t"])
        dead, opened = set(), False
        clutch_of = {}
        rk = defaultdict(list)
        for i, k in enumerate(kills):
            a, v, t = k.get("a"), k.get("v"), k["t"]
            if v not in pls:
                continue
            enemy_kill = a in pls and a != v and side.get(a) != side.get(v)
            if enemy_kill:
                rk[a].append(k)
            # ---- duelo inicial
            if not opened and enemy_kill:
                opened = True
                P[a]["open_att"] += 1; P[a]["open_win"] += 1; P[a]["open_win_" + side[a]] += 1
                P[v]["open_att"] += 1; P[v]["open_loss_" + side[v]] += 1
                P[a]["open_att_" + side[a]] += 1; P[v]["open_att_" + side[v]] += 1
                if me in (a, v):
                    ev["openings"].append({"n": rd["n"], "t": t, "won": a == me, "side": side[me],
                                           "rival": names.get(v if a == me else a), "w": k.get("w"),
                                           "round_won": rd.get("winner") == side[me]})
            # ---- intercambios (Leetify): ¿quién podía devolverla?
            if enemy_kill:
                vp = _pos(pls[v], rd, t - rd["step"])
                mates = [s for s in pls if s != v and side[s] == side[v] and s not in dead and _alive(pls[s], rd, t)]
                near = [s for s in mates if _dist(_pos(pls[s], rd, t), vp, scale) <= NEAR]
                trader = next((k2.get("a") for k2 in kills[i + 1:] if k2.get("v") == a and t < k2["t"] <= t + TRADE
                               and side.get(k2.get("a")) == side[v]), None)
                tried = [s for s in near if _fired(shots.get(s), t, t + TRADE)]
                P[v]["deaths"] += 1
                if near:
                    P[v]["td_opp"] += 1
                    if tried:
                        P[v]["td_att"] += 1
                elif mates:          # con compañeros vivos, pero ninguno cerca
                    P[v]["deaths_iso"] += 1
                if mates:
                    P[v]["deaths_mates"] += 1
                if trader:
                    P[v]["td_succ"] += 1
                for s in set(near) | ({trader} if trader else set()):
                    P[s]["tk_opp"] += 1
                    if s in tried or s == trader:
                        P[s]["tk_att"] += 1
                    if s == trader:
                        P[s]["tk_succ"] += 1
                    if s == me:
                        ev["chances"].append({"n": rd["n"], "t": t, "mate": names.get(v), "att": s in tried or s == trader,
                                              "succ": s == trader, "dist": round(_dist(_pos(pls[s], rd, t), vp, scale))})
                alive_e = sum(1 for s in pls if side[s] != side[v] and s not in dead and _alive(pls[s], rd, t))
                if len(mates) + 1 > alive_e >= 1 and mates and not trader and rd.get("winner") != side[v]:
                    P[v]["deaths_adv"] += 1     # murió con ventaja, nadie la devolvió y se perdió la ronda
                util = _util_value(pls[v], t, weapons)
                if util:
                    P[v]["util_death"] += util
                    P[v]["util_death_n"] += 1
                if v == me:
                    alive_m = len(mates) + 1
                    ev["deaths"].append({"n": rd["n"], "t": t, "near": len(near), "tried": bool(tried), "traded": bool(trader),
                                         "util": util, "opening": i == 0, "mates": alive_m, "enemies": alive_e,
                                         "killer": names.get(a), "w": k.get("w"), "side": side[v],
                                         "round_won": rd.get("winner") == side[v],
                                         "nearest": round(min((_dist(_pos(pls[s], rd, t), vp, scale) for s in mates), default=0))
                                         if mates else None})
            dead.add(v)
            # ---- clutch: el último vivo de su equipo contra 1 o más
            for sd in ("CT", "T"):
                alive_sd = [s for s in start if side[s] == sd and s not in dead]
                alive_en = [s for s in start if side[s] != sd and s not in dead]
                if len(alive_sd) == 1 and alive_en and sum(1 for s in start if side[s] == sd) > 1:
                    x = alive_sd[0]
                    if x not in clutch_of:
                        clutch_of[x] = (len(alive_en), t)
        for x, (vs, t0) in clutch_of.items():
            won = rd.get("winner") == side[x]
            P[x]["clutch_att"] += 1
            P[x]["clutch_win"] += won
            if x == me:
                ev["clutches"].append({"n": rd["n"], "t": t0, "vs": vs, "won": won,
                                       "kills": sum(1 for k in rk.get(x, []) if k["t"] >= t0)})
        for s, ks in rk.items():
            P[s]["kills_r"] += len(ks)
            if len(ks) >= 2:
                P[s]["mk"] += 1
            if len(ks) >= 3:
                P[s]["mk3"] += 1
            if s == me and len(ks) >= 3:
                ev["multi"].append({"n": rd["n"], "t": ks[0]["t"], "k": len(ks)})
        # ---- flashes: a quién cegó cada una y si acabó en baja
        blinds = defaultdict(list)
        for b in rd.get("blinds") or []:
            blinds[b["t"]].append(b)
        for fx in rd.get("effects") or []:
            if fx.get("k") != "flash" or fx.get("p") not in pls:
                continue
            p = fx["p"]
            vic = [b for dt in (0, -1, 1, -2, 2) for b in blinds.get(fx["t"] + dt, []) if b["d"] >= BLIND_MIN]
            en = [b for b in vic if side.get(b["v"]) and side[b["v"]] != side[p]]
            tm = [b for b in vic if side.get(b["v"]) == side[p]]
            led = [b for b in en if any(k.get("v") == b["v"] and side.get(k.get("a")) == side[p]
                                        and fx["t"] <= k["t"] <= fx["t"] + b["d"] * TICK for k in kills)]
            P[p]["flashes"] += 1
            P[p]["fl_en"] += len(en)
            P[p]["fl_tm"] += len([b for b in tm if b["v"] != p])
            P[p]["fl_self"] += len([b for b in tm if b["v"] == p])
            P[p]["fl_kills"] += len(led)
            if en:
                P[p]["fl_time"] += max(b["d"] for b in en)
            if p == me:
                ev["flashes"].append({"n": rd["n"], "t": fx["t"], "en": len(en), "tm": len([b for b in tm if b["v"] != p]),
                                      "self": any(b["v"] == p for b in tm), "led": len(led)})
        for fx in rd.get("effects") or []:
            if fx.get("p") in pls and fx.get("k") == "smoke":
                P[fx["p"]]["smokes"] += 1
        for s in start:
            if s not in dead and _alive(pls[s], rd, rd["end_tick"]):
                P[s]["survived"] += 1

    # ---- granadas que hacen daño (heat.py) y puntería
    for u in spatial.get("utility") or []:
        if u.get("k") in ("he", "molotov") and u.get("p"):
            P[u["p"]]["nade_dmg"] += u.get("dmg") or 0
            P[u["p"]]["he" if u["k"] == "he" else "molos"] += 1
    aims = spatial.get("aim") or {}
    # ---- rating 3.0 y swing de cada uno
    adr = {s: r["adr"] for s, r in mp.items() if r.get("adr") is not None}
    try:
        res, _ = winprob.rating3_players(data, adr)
    except Exception as e:
        print("[informe] rating:", e)
        res = {}
    out = {}
    for s, x in P.items():
        if not x.get("rounds"):
            continue
        r = mp.get(s) or {}
        a = aims.get(s) or {}
        row = {k: round(v, 3) for k, v in x.items()}
        row.update(name=names.get(s) or r.get("name"), me=s == me,
                   team=1 if team_of.get(s) == team_of.get(me) else 0,
                   kills=r.get("kills"), deaths_sb=r.get("deaths"), assists=r.get("assists"), hs_kills=r.get("hs_kills"),
                   adr=r.get("adr"), kast=r.get("kast"), premier=r.get("premier"),
                   rating=(res.get(s) or {}).get("rating", r.get("rating")), swing=(res.get(s) or {}).get("swing"),
                   rating_t=(res.get(s) or {}).get("rating_t"), rating_ct=(res.get(s) or {}).get("rating_ct"),
                   **{k: a.get(k) for k in ("acc", "sacc", "first_acc", "still", "spray", "hs_hits", "xhair", "ttd", "ttk")})
        out[s] = row
    return {"v": VERSION, "me": me, "map": data.get("map"), "players": out, "ev": ev}


def _scale(mp):
    try:
        from . import radar
        return (radar.overview(mp) or {}).get("scale", 5.0)
    except Exception:
        return 5.0


def _i(rd, t, n):
    return max(0, min(n - 1, (t - rd["start"]) // rd["step"]))


def _alive(p, rd, t):
    f = p.get("f") or []
    return bool(f) and bool(f[_i(rd, t, len(f))] & 1)


def _pos(p, rd, t):
    xs = p.get("x") or []
    if not xs:
        return None
    i = _i(rd, t, len(xs))
    x, y = xs[i], p["y"][i]
    if x is None or y is None:
        return None
    return x, y, bool(p["f"][i] & 16) if p.get("f") else False


def _dist(a, b, scale):
    if not a or not b or a[2] != b[2]:
        return math.inf
    return math.hypot(a[0] - b[0], a[1] - b[1]) * scale


def _fired(ts, t0, t1):
    if not ts:
        return False
    i = bisect.bisect_right(ts, t0)
    return i < len(ts) and ts[i] <= t1


def _util_value(p, t, weapons):
    inv = None
    for tt, items in p.get("inv") or []:
        if tt <= t:
            inv = items
        else:
            break
    if not inv:
        return 0
    return sum(NADE_COST.get(weapons[i], 0) for i in inv if 0 <= i < len(weapons))


# ================================================================ caché
def _stamp(match_id):
    from . import replay
    try:
        return Path(replay.cache_path(match_id)).stat().st_mtime
    except Exception:
        return 0.0


def get(match_id, build=True):
    _ensure_table()
    r = db.q_all("SELECT version, stamp, data FROM match_report WHERE match_id=?", (match_id,))
    st = _stamp(match_id)
    if r and r[0]["version"] == VERSION and abs((r[0]["stamp"] or 0) - st) < 1:
        return json.loads(r[0]["data"])
    if not build:
        return None
    with _lock:
        d = compute(match_id)
        if d:
            db.ex("INSERT OR REPLACE INTO match_report (match_id, version, stamp, data) VALUES (?,?,?,?)",
                  (match_id, VERSION, st, json.dumps(d, separators=(",", ":"))))
        return d


def backfill():
    """Calcula las métricas de las partidas con repetición que aún no las tienen."""
    from . import replay
    _ensure_table()
    done = {r["match_id"]: r["version"] for r in db.q_all("SELECT match_id, version FROM match_report")}
    n = 0
    for r in db.q_all("SELECT id FROM matches WHERE status='finished' ORDER BY played_at DESC"):
        if done.get(r["id"]) == VERSION or not replay.available(r["id"]):
            continue
        try:
            if get(r["id"]):
                n += 1
        except Exception as e:
            print("[informe]", r["id"], e)
    return n


def _all_cached():
    _ensure_table()
    rows = db.q_all("""SELECT r.match_id, r.data, m.played_at, m.my_steamid FROM match_report r
                       JOIN matches m ON m.id = r.match_id WHERE r.version=?""", (VERSION,))
    return [(x["match_id"], x["played_at"], json.loads(x["data"])) for x in rows]


# ================================================================ métricas que se muestran
def _div(a, b, k=1.0):
    return k * a / b if b else None


# clave, nombre, ¿más es mejor?, decimales, sufijo, fórmula, mínimo de muestra (clave, n), explicación
M = {
    "rating": ("Rating 3.0", True, 2, "", lambda x: x.get("rating"), None, "1,00 = jugador medio"),
    "swing": ("Round swing", True, 1, " %", lambda x: x.get("swing"), None, "cuánto cambian tus acciones la probabilidad de ganar cada ronda"),
    "adr": ("ADR", True, 0, "", lambda x: x.get("adr"), None, "daño medio por ronda"),
    "kast": ("KAST", True, 0, " %", lambda x: x.get("kast"), None, "rondas con baja, asistencia, supervivencia o intercambio"),
    "mk": ("Rondas multikill", True, 0, " %", lambda x: _div(x.get("mk", 0), x.get("rounds"), 100), None, "rondas con 2 o más bajas"),
    "first_acc": ("Primera bala", True, 0, " %", lambda x: x.get("first_acc"), None, "primeras balas de cada ráfaga que aciertan"),
    "acc": ("Precisión", True, 0, " %", lambda x: x.get("acc"), None, "disparos que aciertan"),
    "sacc": ("Precisión con el rival a la vista", True, 0, " %", lambda x: x.get("sacc"), None,
             "disparos que aciertan, contando solo los hechos con un rival a la vista (sin humos ni prefires)"),
    "hs_hits": ("Impactos a la cabeza", True, 0, " %", lambda x: x.get("hs_hits"), None, "de los impactos, cuántos a la cabeza"),
    "still": ("Disparando quieto", True, 0, " %", lambda x: x.get("still"), None,
              "balas de rifle con un rival a la vista disparadas casi parado (counter-strafe)"),
    "spray": ("Precisión en ráfaga", True, 0, " %", lambda x: x.get("spray"), None,
              "aciertos desde la 4.ª bala de cada ráfaga (control del retroceso)"),
    "xhair": ("Colocación de la mira", False, 1, "°", lambda x: x.get("xhair"), None,
              "grados entre tu mira y el rival en el momento en que aparece"),
    "ttd": ("Tiempo hasta el daño", False, 0, " ms", lambda x: x.get("ttd"), None,
            "desde que aparece el rival hasta que le haces daño"),
    "ttk": ("Tiempo hasta la baja", False, 0, " ms", lambda x: x.get("ttk"), None, "desde el primer impacto hasta la baja"),
    "open_rate": ("Duelos iniciales jugados", True, 0, " %", lambda x: _div(x.get("open_att", 0), x.get("rounds"), 100), None,
                  "rondas en las que tú participas en la primera baja"),
    "open_win": ("Duelos iniciales ganados", True, 0, " %", lambda x: _div(x.get("open_win", 0), x.get("open_att"), 100), ("open_att", 3),
                 "de los duelos iniciales en los que entras, cuántos ganas"),
    "tk_succ": ("Bajas devueltas", True, 0, " %", lambda x: _div(x.get("tk_succ", 0), x.get("tk_opp"), 100), ("tk_opp", 3),
                "de las veces que cae un compañero cerca de ti, cuántas matas al que lo hizo"),
    "tk_att": ("Intentos de devolverla", True, 0, " %", lambda x: _div(x.get("tk_att", 0), x.get("tk_opp"), 100), ("tk_opp", 3),
               "de esas veces, cuántas disparas para devolverla"),
    "td_succ": ("Tus muertes devueltas", True, 0, " %", lambda x: _div(x.get("td_succ", 0), x.get("deaths"), 100), ("deaths", 4),
                "de tus muertes, cuántas devolvió un compañero"),
    "iso": ("Muertes aisladas", False, 0, " %", lambda x: _div(x.get("deaths_iso", 0), x.get("deaths_mates"), 100), ("deaths_mates", 4),
            "muertes con compañeros vivos pero ninguno a menos de 25 m"),
    "fl_en": ("Rivales cegados por flash", True, 2, "", lambda x: _div(x.get("fl_en", 0), x.get("flashes")), ("flashes", 3),
              "más de 1,1 s (menos es «medio ciego»)"),
    "fl_tm": ("Compañeros cegados por flash", False, 2, "", lambda x: _div(x.get("fl_tm", 0), x.get("flashes")), ("flashes", 3),
              "compañeros cegados más de 1,1 s por cada flash"),
    "fl_kills": ("Flashes que acaban en baja", True, 0, " %", lambda x: _div(x.get("fl_kills", 0), x.get("flashes"), 100), ("flashes", 3),
                 "rivales que tu equipo mata mientras siguen ciegos por tu flash"),
    "nade_dmg": ("Daño de granadas por ronda", True, 1, "", lambda x: _div(x.get("nade_dmg", 0), x.get("rounds")), None, "HE y molotov"),
    "util_death": ("Granadas sin usar al morir", False, 0, " $", lambda x: _div(x.get("util_death", 0), x.get("deaths")), ("deaths", 4),
                   "valor medio de las granadas que llevabas al morir"),
    "adv": ("Muertes con ventaja", False, 0, " %", lambda x: _div(x.get("deaths_adv", 0), x.get("deaths"), 100), ("deaths", 4),
            "muertes con más compañeros vivos que rivales, sin devolver y en rondas que se perdieron"),
    "surv": ("Supervivencia", True, 0, " %", lambda x: _div(x.get("survived", 0), x.get("rounds"), 100), None, "rondas que acabas vivo"),
    "clutch": ("Clutches ganados", True, 0, " %", lambda x: _div(x.get("clutch_win", 0), x.get("clutch_att"), 100), ("clutch_att", 2),
               "rondas que ganas siendo el último vivo de tu equipo"),
}
CATS = [
    ("impacto", "Impacto", ["rating", "swing", "adr", "kast", "mk"]),
    ("punteria", "Puntería", ["sacc", "first_acc", "hs_hits", "still", "spray", "xhair", "ttd", "ttk"]),
    ("entrada", "Duelos iniciales", ["open_rate", "open_win"]),
    ("cambios", "Intercambios", ["tk_succ", "tk_att", "td_succ", "iso"]),
    ("granadas", "Granadas", ["fl_en", "fl_kills", "fl_tm", "nade_dmg", "util_death"]),
    ("final", "Supervivencia y clutch", ["surv", "clutch", "adv"]),
]
CAT_OF = {k: c for c, _, ks in CATS for k in ks}
# Qué entrenar si esa categoría es la peor (al estilo de Refrag Coach)
FOCUS = {
    "impacto": "Busca rondas de impacto con tu equipo: entra en los sitios a la vez que otro (el segundo en entrar mata más) y juega los post-plant cerca de la bomba.",
    "punteria": "10 minutos antes de jugar: mapa de aim (Aim Botz o Refrag) con counter-strafe, solo primera bala y la mira a la altura de la cabeza en las esquinas.",
    "entrada": "Si vas a buscar el primer duelo, hazlo con una flash (tuya o de un compañero) y con alguien detrás que pueda devolverla. Si no, deja que entre otro y juega el intercambio.",
    "cambios": "Juega a distancia de intercambio: a pocos metros de un compañero y con ángulo a su esquina. Cuando cae el de delante, asoma enseguida a por el que lo mató.",
    "granadas": "Aprende 2 o 3 granadas de este mapa para tu lado (en Lineups) y úsalas antes de morir: una flash para entrar y un humo o molotov para cortar.",
    "final": "Con ventaja, no busques duelos: espera a tu equipo. En desventaja, guarda el arma si la ronda está perdida y aprovecha el sonido y el tiempo en los clutches.",
}


def _val(key, x):
    lab, hi, dec, suf, fn, need, _ = M[key]
    if need and (x.get(need[0]) or 0) < need[1]:
        return None
    try:
        v = fn(x)
    except Exception:
        return None
    return None if v is None else float(v)


def _pct(v, pool, higher):
    vals = [p for p in pool if p is not None]
    if v is None or len(vals) < 5:
        return None
    worse = sum(1 for p in vals if (p < v if higher else p > v)) + 0.5 * sum(1 for p in vals if p == v)
    return min(99, max(1, round(100 * worse / len(vals))))     # «mejor que el 100 %» no se puede decir con una muestra


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return statistics.mean(vals) if vals else None


def _sd(vals):
    vals = [v for v in vals if v is not None]
    return statistics.pstdev(vals) if len(vals) >= 4 else None


# ================================================================ informe
def report(match_id, played_at, my_premier=None):
    cur = get(match_id)
    if not cur:
        return None
    me = cur["me"]
    mine = cur["players"].get(me)
    if not mine:
        return None
    from .nivel import band_of
    cached = _all_cached()
    # tu media: tus partidas anteriores (las de la misma cuenta)
    hist = sorted([(pa, d["players"][d["me"]]) for mid, pa, d in cached
                   if mid != match_id and d.get("me") == me and d["me"] in d["players"] and (pa or "") < (played_at or "")],
                  key=lambda x: x[0], reverse=True)[:HIST_N]
    if len(hist) < 5:   # aún pocas: todas las demás tuyas
        hist = [(pa, d["players"][d["me"]]) for mid, pa, d in cached if mid != match_id and d.get("me") == me and d["me"] in d["players"]]
    hist = [h for _, h in hist]
    # tu nivel: todos los jugadores medidos de tu franja de Premier (si hay bastantes)
    everyone = [p for mid, pa, d in cached for p in d["players"].values()]
    band = band_of(my_premier or mine.get("premier"))
    pool = [p for p in everyone if band and p.get("premier") and band["lo"] <= p["premier"] <= band["hi"]]
    pool_name = band["name"] if band and len(pool) >= MIN_POOL else None
    if not pool_name:
        pool = everyone
    lobby = [p for s, p in cur["players"].items() if s != me]

    metrics = {}
    for k, (lab, hi, dec, suf, fn, need, expl) in M.items():
        v = _val(k, mine)
        hv = [_val(k, h) for h in hist]
        lv = [_val(k, p) for p in lobby]
        pv = [_val(k, p) for p in pool]
        metrics[k] = {"key": k, "label": lab, "higher": hi, "dec": dec, "suf": suf, "expl": expl, "value": v,
                      "avg": _mean(hv), "sd": _sd(hv), "lobby": _mean(lv), "pct": _pct(v, pv, hi),
                      "lobby_rank": (1 + sum(1 for x in lv if x is not None and (x > v if hi else x < v))) if v is not None else None,
                      "lobby_n": 1 + sum(1 for x in lv if x is not None)}
    cats = []
    for ck, cn, keys in CATS:
        ps = [metrics[k]["pct"] for k in keys if metrics[k]["pct"] is not None]
        cats.append({"key": ck, "name": cn, "score": round(statistics.mean(ps)) if ps else None,
                     "metrics": [metrics[k] for k in keys]})

    good, bad = _insights(cur, mine, metrics)
    scored = [c for c in cats if c["score"] is not None]
    best = max(scored, key=lambda c: c["score"]) if scored else None
    worst = min(scored, key=lambda c: c["score"]) if scored else None
    board = sorted(({"name": p.get("name"), "me": p.get("me"), "team": p.get("team"), "k": p.get("kills"), "d": p.get("deaths_sb"),
                     "a": p.get("assists"), "adr": p.get("adr"), "kast": p.get("kast"), "rating": p.get("rating"),
                     "rating_t": p.get("rating_t"), "rating_ct": p.get("rating_ct"),
                     "swing": p.get("swing"), "ow": int(p.get("open_win", 0)), "ol": int(p.get("open_att", 0) - p.get("open_win", 0)),
                     "tk": int(p.get("tk_succ", 0)), "fl": int(p.get("fl_en", 0)), "ud": int(p.get("nade_dmg", 0)),
                     "clutch": f"{int(p.get('clutch_win', 0))}/{int(p.get('clutch_att', 0))}" if p.get("clutch_att") else "",
                     "premier": p.get("premier")} for p in cur["players"].values()),
                   key=lambda r: (-(r["team"] or 0), -(r["rating"] or 0)))
    rank = 1 + sum(1 for p in cur["players"].values() if (p.get("rating") or 0) > (mine.get("rating") or 0))
    return {"metrics": metrics, "cats": cats, "good": good, "bad": bad, "board": board,
            "verdict": _verdict(mine, metrics, rank, len(cur["players"]), best, worst),
            "focus": {"cat": worst["name"], "key": worst["key"], "text": FOCUS[worst["key"]]} if worst and worst["score"] < 50 else None,
            "ref": {"hist": len(hist), "pool": len(pool), "band": pool_name, "lobby": len(lobby)}}


def _verdict(mine, metrics, rank, n, best, worst):
    """Resumen de una línea. Va por piezas para que la página las traduzca por separado."""
    r = mine.get("rating")
    if r is None:
        return None
    tier = ("Partida excepcional" if r >= 1.30 else "Muy buena partida" if r >= 1.10 else
            "Partida en la media" if r >= 0.95 else "Partida floja")
    avg = metrics["rating"]["avg"]
    return {"tier": tier, "rating": r, "rank": rank, "n": n, "avg": avg, "delta": (r - avg) if avg else None,
            "best": {"name": best["name"], "score": best["score"]} if best and best["score"] >= 60 else None,
            "worst": {"name": worst["name"], "score": worst["score"]} if worst and worst["score"] <= 40 and worst is not best else None}


# ---------------------------------------------------------------- consejos con pruebas
def _rounds_list(items, key="n", limit=6):
    ns = sorted({x[key] for x in items})
    return ", ".join(map(str, ns[:limit])) + ("…" if len(ns) > limit else "")


def _ev(items, limit=8):
    """Rondas para la Replay: [{n, t}] (t = unos segundos antes del momento)."""
    seen, out = set(), []
    for x in sorted(items, key=lambda x: (x["n"], x["t"])):
        if x["n"] in seen:
            continue
        seen.add(x["n"])
        out.append({"n": x["n"], "t": max(0, x["t"] - 5 * TICK)})
    return out[:limit]


def _z(m):
    """Cuántas desviaciones estás por encima (+, mejor) o por debajo (−, peor) de tu media."""
    v, avg, sd, hi = m["value"], m["avg"], m["sd"], m["higher"]
    if v is None or avg is None:
        return None
    d = (v - avg) if hi else (avg - v)
    return d / sd if sd else (d / abs(avg) * 3 if avg else 0.0)


def _worse(m):
    """Gravedad (0 = no es un problema de esta partida). Hace falta ir peor que tu media y que tu nivel,
    salvo que una de las dos cosas sea muy marcada."""
    pct, z = m["pct"], _z(m)
    if m["value"] is None or (z is not None and z >= 0.3):
        return 0
    lvl = pct is not None and pct <= 35
    own = z is not None and z <= -0.3
    if not ((lvl and (own or z is None)) or (z is not None and z <= -1.2 and (pct is None or pct <= 50))
            or (pct is not None and pct <= 8)):
        return 0
    return round((max(0, 35 - pct) / 10 if pct is not None else 0) + (min(3, -z) if z is not None and z < 0 else 0) + 1, 2)


def _better(m):
    pct, z = m["pct"], _z(m)
    if m["value"] is None or (z is not None and z <= -0.3):
        return 0
    lvl = pct is not None and pct >= 65
    own = z is not None and z >= 0.3
    if not ((lvl and (own or z is None)) or (z is not None and z >= 1.2 and (pct is None or pct >= 50))
            or (pct is not None and pct >= 92)):
        return 0
    return round((max(0, pct - 65) / 10 if pct is not None else 0) + (min(3, z) if z is not None and z > 0 else 0) + 1, 2)


def _f(v, dec=0):
    return f"{v:.{dec}f}".replace(".", ",") if v is not None else "—"


def _cmp(m):
    """Comparación de una métrica (la página la pone entre paréntesis): «tu media X; mejor que el Y % de tu nivel»."""
    bits = []
    if m["avg"] is not None:
        bits.append(f"tu media {_f(m['avg'], m['dec'])}{m['suf']}")
    if m["pct"] is not None:
        bits.append(f"mejor que el {m['pct']} % de tu nivel")
    return "; ".join(bits)


def _insights(cur, mine, M_):
    ev = cur["ev"]
    bad, good = [], []

    def add(lst, cat, sev, title, text, tip=None, rounds=None, ref=None):
        if sev > 0:
            lst.append({"cat": cat, "sev": round(sev, 2), "title": title, "text": text, "tip": tip,
                        "ref": _cmp(ref) if ref else None, "rounds": rounds or []})

    deaths = ev["deaths"]
    # ---- intercambios
    with_mates = [d for d in deaths if d["mates"] > 1]
    iso = [d for d in with_mates if not d["near"]]
    add(bad, "cambios", _worse(M_["iso"]), "Muertes sin apoyo",
        f"En {len(iso)} de tus {len(with_mates)} muertes con compañeros vivos, ninguno estaba a menos de 25 m para devolverla "
        f"(rondas {_rounds_list(iso)}).",
        "Juega a distancia de intercambio: que un compañero pueda asomar justo después de ti.", _ev(iso), M_["iso"])
    left = [d for d in deaths if d["near"] and not d["traded"]]
    m = M_["td_succ"]
    if len(left) >= 3 and _worse(m):
        add(bad, "cambios", _worse(m) + 0.3, "Te dejaron sin cambiar",
            f"En {len(left)} muertes tenías un compañero cerca y nadie la devolvió (rondas {_rounds_list(left)}). "
            f"Solo se devolvieron el {_f(m['value'])} % de tus muertes.",
            "Antes de asomar, comprueba que el compañero mira a tu esquina, o asomad a la vez (uno alto y otro bajo).", _ev(left), m)
    ch = ev["chances"]
    m = M_["tk_succ"]
    noatt = [c for c in ch if not c["att"]]
    succ = sum(1 for c in ch if c["succ"])
    add(bad, "cambios", _worse(m), "Bajas sin devolver",
        f"Cayeron compañeros cerca de ti {len(ch)} veces y devolviste {succ}."
        + (f" En {len(noatt)} ni llegaste a disparar (rondas {_rounds_list(noatt)})." if noatt else ""),
        "Cuando cae el de delante, el que lo mató está a la vista y recargando o girándose: asoma enseguida a por él.",
        _ev(noatt or ch), m)
    if len(ch) >= 3:
        add(good, "cambios", _better(m), "Buenos intercambios",
            f"Devolviste {succ} de las {len(ch)} bajas de compañeros que cayeron cerca de ti.",
            rounds=_ev([c for c in ch if c["succ"]]), ref=m)
    # ---- duelos iniciales
    op = ev["openings"]
    lost = [o for o in op if not o["won"]]
    won_r = [o for o in op if o["won"]]
    m = M_["open_win"]
    if len(op) >= 3:
        by_side = defaultdict(lambda: [0, 0])
        for o in op:
            by_side[o["side"]][0 if o["won"] else 1] += 1
        sides = " · ".join(f"{s}: {w}–{l}" for s, (w, l) in sorted(by_side.items()))
        add(bad, "entrada", _worse(m), "Primeros duelos perdidos",
            f"Perdiste {len(lost)} de {len(op)} duelos iniciales ({sides}); rondas {_rounds_list(lost)}. "
            f"De esas rondas tu equipo ganó {sum(1 for o in lost if o['round_won'])}.",
            "Busca el primer contacto con una flash o con alguien detrás que pueda devolverla; si no, deja que entre otro.", _ev(lost), m)
        add(good, "entrada", _better(m), "Abriste las rondas",
            f"Ganaste {len(won_r)} de {len(op)} duelos iniciales ({sides}) y tu equipo ganó {sum(1 for o in won_r if o['round_won'])} de esas rondas.",
            rounds=_ev(won_r), ref=m)
    # ---- granadas
    fl = ev["flashes"]
    m = M_["fl_tm"]
    tmf = [f for f in fl if f["tm"]]
    add(bad, "granadas", _worse(m), "Flashes a tu equipo",
        f"{len(tmf)} de tus {len(fl)} flashes cegaron a compañeros (rondas {_rounds_list(tmf)}).",
        "Avisa antes de tirarla y haz que explote por encima de la esquina, no delante de los tuyos.", _ev(tmf), m)
    m = M_["util_death"]
    ud = [d for d in deaths if d["util"]]
    add(bad, "granadas", _worse(m), "Granadas sin usar",
        f"Moriste con granadas encima en {len(ud)} rondas, {_thou(sum(d['util'] for d in ud))} $ sin usar en total "
        f"(rondas {_rounds_list(ud)}).",
        "Si vas a asomar a un duelo, tira antes la flash o el molotov: muerta, la granada no sirve.", _ev(ud), m)
    m = M_["fl_en"]
    useless = [f for f in fl if not f["en"] and not f["tm"]]
    add(bad, "granadas", _worse(m), "Flashes que no ciegan",
        f"Tus flashes cegaron de media a {_f(m['value'], 2)} rivales"
        + (f"; {len(useless)} de {len(fl)} no cegaron a nadie (rondas {_rounds_list(useless)})." if useless else "."),
        "Prueba flashes «pop» que exploten al llegar a la esquina (rebotadas o por encima), y aprende 2 o 3 en Lineups.", _ev(useless), m)
    m2 = M_["fl_kills"]
    nl = sum(f["led"] for f in fl)
    gm = m if _better(m) >= _better(m2) else m2
    add(good, "granadas", max(_better(m), _better(m2)), "Flashes útiles",
        f"Tus {len(fl)} flashes cegaron a {sum(f['en'] for f in fl)} rivales más de 1,1 s"
        + ("." if not nl else f" y {nl} de ellos murieron mientras seguían ciegos." if nl != 1 else " y uno murió mientras seguía ciego."),
        rounds=_ev([f for f in fl if f["led"]]), ref=gm)
    m = M_["nade_dmg"]
    add(good, "granadas", _better(m), "Daño con granadas", f"{_f(m['value'], 1)} de daño con HE y molotov por ronda.", ref=m)
    # ---- puntería
    for k, title, gtitle, txt, tip in (
            ("first_acc", "Primera bala", "Primera bala fina", "Tu primera bala acertó el {0} %.",
             "Calienta antes de jugar y prioriza el primer disparo: para, apunta a la cabeza y dispara."),
            ("sacc", "Fallos con el rival a la vista", "Precisión con el rival a la vista",
             "Con un rival a la vista acertaste el {0} % de tus disparos.",
             "No dispares corriendo ni en ráfagas largas a distancia: para, apunta y tira ráfagas cortas."),
            ("still", "Disparos en movimiento", "Buen counter-strafe",
             "El {0} % de tus balas de rifle con un rival a la vista salieron casi parado.",
             "Haz counter-strafe: suelta la tecla y pulsa la contraria justo antes de disparar."),
            ("spray", "Ráfagas descontroladas", "Buen control de la ráfaga",
             "Desde la 4.ª bala de cada ráfaga acertaste el {0} %.",
             "Practica el retroceso de la AK y la M4 (Recoil Master en el Workshop) o corta en ráfagas de 3 o 4 balas."),
            ("xhair", "Mira mal colocada", "Mira bien colocada", "Cuando aparecía el rival, tu mira estaba a {0}° de él (mediana).",
             "Lleva la mira a la altura de la cabeza y pegada a la esquina por la que puede salir el rival."),
            ("ttd", "Reacción lenta", "Reacción rápida", "Tardaste {0} ms en hacer daño desde que aparecía el rival.",
             "Espera los asomos con la mira ya puesta en el ángulo y sin mirar a otro sitio: así solo tienes que disparar."),
            ("hs_hits", "Pocos impactos a la cabeza", "Impactos a la cabeza", "El {0} % de tus impactos fueron a la cabeza.",
             "Sube la mira: la mayoría de tus impactos van al cuerpo.")):
        m = M_[k]
        t = txt.format(_f(m["value"], m["dec"]))
        add(bad, "punteria", _worse(m), title, t, tip, ref=m)
        add(good, "punteria", _better(m), gtitle, t, ref=m)
    # ---- impacto y finales
    m = M_["swing"]
    add(good, "impacto", _better(m), "Bajas que deciden rondas",
        f"Tus acciones movieron un {_f(m['value'], 1)} % por ronda la probabilidad de ganar.", ref=m)
    add(bad, "impacto", _worse(m), "Poco impacto en las rondas",
        f"Tu round swing fue {_f(m['value'], 1)} % por ronda: tus bajas llegaron cuando la ronda ya estaba decidida "
        "o tus muertes costaron mucho.", "Mira en la gráfica de probabilidad qué muertes hundieron las rondas.", ref=m)
    mk = ev["multi"]
    if mk:
        add(good, "impacto", 1.5 + len(mk) * 0.7, "Rondas de varias bajas",
            f"{len(mk)} {'ronda' if len(mk) == 1 else 'rondas'} con 3 o más bajas (rondas {_rounds_list(mk)}).", rounds=_ev(mk))
    cl = ev["clutches"]
    wcl = [c for c in cl if c["won"]]
    if wcl:
        lst = " · ".join("R{} 1v{}".format(c["n"], c["vs"]) for c in wcl)
        add(good, "final", 1.5 + sum(c["vs"] for c in wcl) * 0.8, "Clutch ganado",
            f"Clutches ganados: {lst} (de {len(cl)} que jugaste).",
            rounds=_ev(wcl))
    adv = [d for d in deaths if d["mates"] > d["enemies"] >= 1 and d["mates"] >= 2 and not d["round_won"] and not d["traded"]]
    m = M_["adv"]
    if len(adv) >= 2:
        add(bad, "final", _worse(m), "Muertes con ventaja",
            f"En {len(adv)} rondas moriste con más compañeros vivos que rivales, nadie la devolvió y se perdió la ronda "
            f"(rondas {_rounds_list(adv)}).",
            "Con ventaja no hace falta buscar duelos: juega junto a tu equipo y deja que el rival venga a ti.", _ev(adv), m)
    m = M_["surv"]
    add(good, "final", _better(m), "Sobreviviste mucho", f"Acabaste vivo el {_f(m['value'])} % de las rondas.", ref=m)

    bad.sort(key=lambda x: -x["sev"])
    good.sort(key=lambda x: -x["sev"])
    return _pick(good, 4), _pick(bad, 4)


def _thou(v):
    return f"{int(round(v)):,}".replace(",", ".")


def _pick(items, n):
    """Los más importantes, uno por categoría (para que no salga todo de lo mismo)."""
    out, per = [], defaultdict(int)
    for x in items:
        if per[x["cat"]] >= 1:
            continue
        per[x["cat"]] += 1
        out.append(x)
        if len(out) >= n:
            break
    return out
