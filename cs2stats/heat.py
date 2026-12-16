"""Datos espaciales y de puntería de una demo: mapas de calor y análisis de aim."""
import math
import statistics
from collections import defaultdict

from .demoparse import DemoParser

from . import demoevents, radar

TICKRATE = 64
SIDE = {2: "T", 3: "CT"}
UTIL_EVENTS = {
    "smokegrenade_detonate": "smoke",
    "flashbang_detonate": "flash",
    "hegrenade_detonate": "he",
    "inferno_startburn": "molotov",
}
NOT_GUNS = ("knife", "bayonet", "grenade", "flashbang", "molotov", "decoy", "c4", "taser", "inferno")
SHOTGUNS = ("nova", "xm1014", "mag7", "sawedoff")
BURST_GAP = 26          # ticks (~0,4 s) sin disparar = el siguiente disparo es "primera bala"
# Velocidad máxima de cada rifle (u/s). Como en Leetify, el counter-strafe se mide solo con rifles: la bala
# sale con precisión completa por debajo del 34 % de la velocidad máxima del arma (73 u/s con la AK)
RIFLE_SPEED = {"ak47": 215, "m4a1": 225, "m4a1_silencer": 225, "galilar": 215, "famas": 220, "aug": 220,
               "sg556": 210}
STILL_FRAC = 0.34
AUTOMATIC = set(RIFLE_SPEED) | {"mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon", "m249", "negev"}
SPRAY_GAP = 16          # ticks (0,25 s) entre balas: con más, empieza otra ráfaga
SPRAY_FROM = 4          # la ráfaga cuenta desde la 4.ª bala (las tres primeras casi no tienen retroceso)
HIT_WIN = 2             # un impacto es de la última bala que disparó el atacante, como mucho 2 ticks antes
# Quién ve a quién: CS2 guarda en la demo una marca por jugador (approximate_spotted_by) que solo se
# actualiza cada 33 ticks (~0,5 s). El rival apareció en algún momento del medio segundo anterior a la
# actualización en que se enciende: se toma el punto medio (si no, todo saldría ~0,25 s más rápido)
SPOT_EVERY = 33
SPOT_STEP = 3           # alrededor de cada duelo se lee cada 3 ticks (la actualización se sitúa con ±1 tick)
SPOT_BACK, SPOT_AHEAD = 3 * TICKRATE, TICKRATE
SPOT_LAG = 16           # para cada disparo, la marca se lee 16 ticks después: refleja lo que se veía al disparar
TTD_MAX = TICKRATE      # como Leetify: un «tiempo hasta el daño» de 1 s o más no es una reacción
EYE, EYE_DUCK = 64.06, 46.04   # altura de los ojos de pie y agachado


def _sid(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).split(".")[0]
    return s if s not in ("0", "", "nan") else None


def _z(v):
    """Altura en el juego (para practicar el sitio con setpos: cs2stats/practica.py)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else round(v)


def _rec(df):
    return df.to_dict("records") if df is not None and len(df) else []


def _gun(w):
    w = str(w or "").replace("weapon_", "")
    return w and not any(x in w for x in NOT_GUNS)


def _start_tick(evs):
    """Tick en que empieza la partida de verdad (tras el calentamiento)."""
    for ev in ("round_announce_match_start", "begin_new_match"):
        e = evs.get(ev) or []
        if e:
            return max(int(x["tick"]) for x in e)
    return 0


def analyze(path, map_name):
    p = DemoParser(str(path))
    evs = demoevents.all_events(path, p)
    start = _start_tick(evs)
    ov = radar.overview(map_name)
    if not ov:
        raise ValueError(f"No hay radar para {map_name}")
    lower_z = ov.get("lower_max_z")

    def px(x, y, z):
        a, b = radar.to_pixel(ov, x, y)
        layer = "lower" if lower_z is not None and z is not None and z < lower_z else ""
        return round(a, 1), round(b, 1), layer

    def ev(name, **kw):   # los datos de jugador (kw) ya vienen en la lectura compartida
        return [r for r in evs.get(name, []) if int(r["tick"]) >= start]

    rounds_other = ["total_rounds_played"]
    players = {}

    # Ronda de cada evento: las kills post-ronda cuentan para la ronda que acaba de terminar
    import bisect as _bis
    ends = sorted({int(r["tick"]) for r in ev("round_end")})
    official = sorted({int(r["tick"]) for r in ev("round_officially_ended")})
    n_rounds = max(len(ends), 1)
    bounds = official if len(official) >= n_rounds - 1 else ends

    def rnd(tick):
        return min(_bis.bisect_left(bounds, int(tick)) + 1, n_rounds)

    # ---------- Kills ----------
    kills = []
    for d in ev("player_death", player=["X", "Y", "Z", "team_num"], other=rounds_other):
        a, v = _sid(d.get("attacker_steamid")), _sid(d.get("user_steamid"))
        if not v or d.get("user_X") is None or (isinstance(d.get("user_X"), float) and math.isnan(d["user_X"])):
            continue
        if v:
            players.setdefault(v, d.get("user_name"))
        vx, vy, vl = px(d["user_X"], d["user_Y"], d["user_Z"])
        k = {"r": rnd(d["tick"]), "v": v, "vx": vx, "vy": vy, "vl": vl, "vz": _z(d.get("user_Z")),
             "vs": SIDE.get(d.get("user_team_num")), "w": str(d.get("weapon") or ""), "hs": bool(d.get("headshot")),
             "t": int(d["tick"])}
        # a través de humo o de pared (para las señales de trampas: se comparan con el resto de jugadores)
        try:
            pen = float(d.get("penetrated") or 0)
        except (TypeError, ValueError):
            pen = 0.0
        if d.get("thrusmoke"):
            k["smk"] = True
        if pen > 0 and not math.isnan(pen):
            k["wb"] = True
        if a and a != v and d.get("attacker_X") is not None and not (isinstance(d["attacker_X"], float) and math.isnan(d["attacker_X"])):
            players.setdefault(a, d.get("attacker_name"))
            ax, ay, al = px(d["attacker_X"], d["attacker_Y"], d["attacker_Z"])
            k.update(a=a, ax=ax, ay=ay, al=al, az=_z(d.get("attacker_Z")), as_=SIDE.get(d.get("attacker_team_num")),
                     tk=d.get("attacker_team_num") == d.get("user_team_num"))
        kills.append(k)

    # ---------- Utilidad ----------
    blind = defaultdict(list)  # entityid -> [(víctima, ¿enemigo?, segundos)]
    for b in ev("player_blind", player=["team_num"]):
        blind[b.get("entityid")].append((_sid(b.get("user_steamid")),
                                         b.get("user_team_num") != b.get("attacker_team_num"),
                                         float(b.get("blind_duration") or 0)))
    hurts = ev("player_hurt", player=["team_num"])
    nade_dmg = defaultdict(list)  # (atacante, arma) -> [(tick, daño real aprox)]
    for h in hurts:
        w = h.get("weapon")
        if w in ("hegrenade", "inferno", "molotov", "incgrenade") and h.get("attacker_team_num") != h.get("user_team_num"):
            nade_dmg[(_sid(h.get("attacker_steamid")), "he" if w == "hegrenade" else "molotov")].append(
                (int(h["tick"]), min(int(h.get("dmg_health") or 0), 100)))

    side_of = {}  # steamid -> último lado visto (para los eventos sin equipo)
    utility = []
    for evname, kind in UTIL_EVENTS.items():
        for u in ev(evname, player=["team_num"], other=rounds_other):
            sid = _sid(u.get("user_steamid"))
            if not sid or u.get("x") is None:
                continue
            x, y, layer = px(u["x"], u["y"], u["z"])
            side = SIDE.get(u.get("user_team_num"))
            item = {"r": rnd(u["tick"]), "k": kind, "p": sid, "x": x, "y": y,
                    "l": layer, "s": side, "t": int(u["tick"])}
            if kind == "flash":
                hits = [h for h in blind.get(u.get("entityid"), []) if h[0] != sid]
                item["en"] = sum(1 for v, enemy, dur in hits if enemy and dur >= 1.0)      # enemigos cegados
                item["tm"] = sum(1 for v, enemy, dur in hits if not enemy and dur >= 1.0)  # compañeros cegados
                item["bs"] = round(sum(dur for v, enemy, dur in hits if enemy), 1)         # segundos de ceguera
            elif kind == "he":
                item["dmg"] = sum(d for t, d in nade_dmg[(sid, "he")] if 0 <= t - item["t"] <= 2)
            elif kind == "molotov":
                item["dmg"] = sum(d for t, d in nade_dmg[(sid, "molotov")] if 0 <= t - item["t"] <= 7 * TICKRATE)
            utility.append(item)
            players.setdefault(sid, u.get("user_name"))

    # ---------- Puntería ----------
    import bisect
    fires = sorted((f for f in ev("weapon_fire") if _gun(f.get("weapon")) and _sid(f.get("user_steamid"))),
                   key=lambda f: int(f["tick"]))
    gun_hurts = [h for h in hurts if _gun(h.get("weapon")) and h.get("attacker_team_num") != h.get("user_team_num")
                 and _sid(h.get("attacker_steamid"))]

    # Cada bala: [tick, tirador, arma, velocidad, ¿primera bala?, nº en la ráfaga, ¿acertó?, ¿veía a un rival?,
    #             ¿veía a un rival al empezar la ráfaga?]
    shots, by_shooter, last = [], defaultdict(list), {}
    for f in fires:
        s, t = _sid(f["user_steamid"]), int(f["tick"])
        w = str(f.get("weapon") or "").replace("weapon_", "")
        prev = last.get(s)
        gap = t - prev[0] if prev else 10 ** 9
        n_burst = prev[1] + 1 if prev and gap <= SPRAY_GAP and prev[2] == w else 1
        sp = math.hypot(f.get("user_velocity_X") or 0, f.get("user_velocity_Y") or 0)
        by_shooter[s].append(len(shots))
        shots.append([t, s, w, sp, gap > BURST_GAP and not any(x in w for x in SHOTGUNS), n_burst, False, None, None])
        last[s] = (t, n_burst, w)
    fire_ticks = {s: [shots[i][0] for i in idx] for s, idx in by_shooter.items()}
    # Cada impacto es de la última bala de ese atacante (las balas no viajan: mismo tick o el siguiente).
    # Así una bala que da a dos rivales, o los perdigones de una escopeta, cuentan como un solo acierto
    hit_shot = []                                  # (atacante, víctima, tick de la bala)
    for h in gun_hurts:
        s, t = _sid(h["attacker_steamid"]), int(h["tick"])
        ft = fire_ticks.get(s)
        i = bisect.bisect_right(ft, t) - 1 if ft else -1
        if i >= 0 and t - ft[i] <= HIT_WIN:
            shots[by_shooter[s][i]][6] = True
            hit_shot.append((s, _sid(h.get("user_steamid")), ft[i]))

    aim = defaultdict(lambda: {"hurts": 0, "hs": 0, "groups": defaultdict(int), "ttk": []})
    for h in gun_hurts:
        a = aim[_sid(h["attacker_steamid"])]
        a["hurts"] += 1
        g = str(h.get("hitgroup") or "")
        group = ("head" if g == "head" else "chest" if g in ("chest", "neck") else "stomach" if g == "stomach"
                 else "arms" if "arm" in g else "legs" if "leg" in g else "other")
        a["groups"][group] += 1
        if group == "head":
            a["hs"] += 1

    # Duelos: primer impacto de A sobre V (tras 5 s sin darle) → TTK, tiempo hasta el daño y mira
    first_hit = {}
    for h in gun_hurts:
        key = (_sid(h["attacker_steamid"]), _sid(h["user_steamid"]))
        t = int(h["tick"])
        if key not in first_hit or t - first_hit[key][-1] > 5 * TICKRATE:
            first_hit.setdefault(key, []).append(t)
    for k in kills:
        if k.get("a") and not k.get("tk") and _gun(k["w"]):
            starts = [t for t in first_hit.get((k["a"], k["v"]), []) if t <= k["t"]]
            if starts and k["t"] - starts[-1] <= 5 * TICKRATE:
                aim[k["a"]]["ttk"].append((k["t"] - starts[-1]) * 1000 / TICKRATE)
    duels = [(a, v, t) for (a, v), ts in first_hit.items() for t in ts]

    # Una sola lectura por ticks (cada una recorre la demo entera): alrededor de cada duelo (cada 3 ticks),
    # en cada disparo (¿veía a algún rival?) y el rastro de posiciones (cada 2 s)
    win = set()
    for a, v, t in duels:
        win.update(range(t - SPOT_BACK, t + SPOT_AHEAD, SPOT_STEP))
    trail = set(range(start, max(k["t"] for k in kills) + 1, 2 * TICKRATE)) if kills else set()
    want = sorted(win | {sh[0] + d for sh in shots for d in (-1, SPOT_LAG)} | trail)
    # tick → steamid → (x, y, z, pitch, yaw, vivo, equipo, {quién lo ve}, cuánto está agachado)
    state = defaultdict(dict)
    spot_ok = False
    if want:
        props = ["X", "Y", "Z", "pitch", "yaw", "is_alive", "team_num", "approximate_spotted_by", "duck_amount"]
        tab = None
        for pr in (props, props[:7]):     # sin la marca de «visto» (lector antiguo): al menos posición y mira
            try:
                tab = p.parse_ticks(pr, ticks=want)
                break
            except Exception:
                tab = None
        if tab is not None and len(tab):
            C = {c: tab[c] for c in tab.columns}
            spot_ok = "approximate_spotted_by" in C
            n = len(tab)
            none, empty = [None] * n, frozenset()
            for tk, sd, x, y, z, pi, ya, al, tm, sb, du in zip(
                    C["tick"], C["steamid"], C["X"], C["Y"], C["Z"], C["pitch"], C["yaw"], C["is_alive"],
                    C["team_num"], C.get("approximate_spotted_by", none), C.get("duck_amount", none)):
                s = _sid(sd)
                if s:
                    state[int(tk)][s] = (x, y, z, pi, ya, bool(al), tm,
                                         frozenset(str(q) for q in sb) if sb else empty, du or 0.0)

    def eye(P):
        return P[2] + EYE - (EYE - EYE_DUCK) * min(1.0, max(0.0, P[8]))

    def angle(A, V):
        """Grados entre donde mira A y los ojos de V."""
        dx, dy, dz = V[0] - A[0], V[1] - A[1], eye(V) - eye(A)
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if not dist >= 1:
            return None
        pr, yr = math.radians(A[3]), math.radians(A[4])
        vx, vy, vz = math.cos(pr) * math.cos(yr), math.cos(pr) * math.sin(yr), -math.sin(pr)
        return math.degrees(math.acos(max(-1.0, min(1.0, (vx * dx + vy * dy + vz * dz) / dist))))

    def sees(tk, a, v):
        V = state.get(tk, {}).get(v)
        return bool(V) and a in V[7]

    if spot_ok:
        # ¿Tenía a la vista a algún rival vivo? Vivo justo antes del disparo (en el tick de una bala que mata, la
        # víctima ya sale muerta) y marca leída SPOT_LAG ticks después (la marca va con retraso)
        for sh in shots:
            before, later = state.get(sh[0] - 1, {}), state.get(sh[0] + SPOT_LAG, {})
            me = before.get(sh[1])
            team = me[6] if me else None
            sh[7] = any(V[5] and V[6] != team and o in later and sh[1] in later[o][7]
                        for o, V in before.items() if o != sh[1])
        for s, idx in by_shooter.items():
            burst = None
            for i in idx:
                if shots[i][5] == 1:
                    burst = shots[i][7]
                shots[i][8] = burst

    # Rivales a los que el tirador dio por primera vez en la ronda sin tenerlos a la vista (ni justo antes ni al
    # leer la marca): a través de humo o pared, o asomadas de menos de medio segundo (la marca va con retraso).
    # Se cuenta el primer impacto a cada rival en cada ronda (una ráfaga a través de un humo es una sola vez).
    # Lo normal depende mucho del mapa: se compara con los otros 9 de la partida, nunca con un umbral fijo
    unseen = defaultdict(list)                     # tirador → [[ronda, tick] de esos primeros impactos]
    hits_spot = defaultdict(int)                   # tirador → rivales distintos a los que dio en cada ronda
    if spot_ok:
        firsts = set()
        for a, v, t in sorted(hit_shot, key=lambda x: x[2]):
            if not v or (a, v, rnd(t)) in firsts:
                continue
            firsts.add((a, v, rnd(t)))
            hits_spot[a] += 1
            if not (sees(t - 1, a, v) or sees(t + SPOT_LAG, a, v)):
                unseen[a].append([rnd(t), t])

    # Tiempo hasta el daño y mira al aparecer el rival. La marca de «visto» cambia solo cada 33 ticks: si se
    # enciende en la actualización u, el rival apareció entre u − 33 y u (o el impacto, si llegó antes)
    ttd, pre = defaultdict(list), defaultdict(list)
    fast, close = defaultdict(list), defaultdict(list)    # duelos más rápidos / mira más cerca, para verlos
    for a, v, t in duels if spot_ok else ():
        lo0 = t - SPOT_BACK
        if sees(t, a, v):
            s0 = t
            while s0 - SPOT_STEP >= lo0 and sees(s0 - SPOT_STEP, a, v):
                s0 -= SPOT_STEP
            if s0 - SPOT_STEP < lo0:
                continue                   # ya lo veía hace más de 3 s: no es una reacción
            u = s0 - 1                     # la actualización cayó entre la lectura anterior y esta
            lo, hi = u - SPOT_EVERY, u
        else:
            s1 = next((x for x in range(t + SPOT_STEP, t + SPOT_AHEAD, SPOT_STEP) if sees(x, a, v)), None)
            if s1 is None or s1 - 1 - SPOT_EVERY >= t:
                continue                   # no consta que lo viera (humo, pared, asomada de menos de 0,5 s)
            lo, hi = s1 - 1 - SPOT_EVERY, t
        mid = (lo + hi) / 2
        if t - mid >= TTD_MAX:
            continue
        ttd[a].append((t - mid) * 1000 / TICKRATE)
        # (estimado, ronda, primer tick en que pudo aparecer, lo máximo que pudo tardar): por duelo solo se sabe
        # que apareció dentro de una ventana de medio segundo, así que lo que se enseña es el máximo
        fast[a].append((round((t - mid) * 1000 / TICKRATE), rnd(t), int(lo), round((t - lo) * 1000 / TICKRATE)))
        mt = t - SPOT_STEP * round((t - mid) / SPOT_STEP)
        A, V = state.get(mt, {}).get(a), state.get(mt, {}).get(v)
        if A and V and A[5] and V[5]:
            g = angle(A, V)
            if g is not None:
                pre[a].append(g)
                close[a].append((round(g, 1), rnd(t), int(mid)))

    def pct(x, n, need=1):
        return round(100 * x / n, 1) if n >= need else None

    aim_out = {}
    for s, idx in by_shooter.items():
        sh = [shots[i] for i in idx]
        a = aim[s]
        first = [x for x in sh if x[4]]
        seen = [x for x in sh if x[7]]
        # counter-strafe (como Leetify): balas de rifle disparadas con un rival a la vista (o todas, si la demo
        # no lo dice) y cuántas salieron casi parado
        rifle = [x for x in sh if x[2] in RIFLE_SPEED and x[7] is not False]
        still = [x for x in rifle if x[3] <= STILL_FRAC * RIFLE_SPEED[x[2]]]
        spray = [x for x in sh if x[2] in AUTOMATIC and x[5] >= SPRAY_FROM and x[8] is not False]
        tk = a["ttk"]
        aim_out[s] = {
            "shots": len(sh), "hits": sum(1 for x in sh if x[6]),
            "acc": pct(sum(1 for x in sh if x[6]), len(sh)),
            "sacc": pct(sum(1 for x in seen if x[6]), len(seen), 10) if spot_ok else None,
            "hs_hits": pct(a["hs"], a["hurts"]),
            "first_acc": pct(sum(1 for x in first if x[6]), len(first)),
            "still": pct(len(still), len(rifle), 10),
            "spray": pct(sum(1 for x in spray if x[6]), len(spray), 8),
            # TTK solo de duelos de varias balas; los de un disparo van aparte
            "ttk": round(statistics.median([t for t in tk if t > 0])) if any(t > 0 for t in tk) else None,
            "onetap": round(100 * sum(1 for t in tk if t == 0) / len(tk)) if tk else None,
            "xhair": round(statistics.median(pre[s]), 1) if len(pre[s]) >= 3 else None,
            "ttd": _iqm(ttd[s]) if len(ttd[s]) >= 3 else None,
            "unseen": pct(len(unseen[s]), hits_spot[s], 8) if spot_ok else None,
            "unseen_t": unseen[s][:30],
            "ttd_t": [[r, tk, ms, mx] for ms, r, tk, mx in sorted(fast[s])[:6]],   # [ronda, tick, ms, ms máx.]
            "xhair_t": [[r, tk, g] for g, r, tk in sorted(close[s])[:6]],      # [ronda, tick, grados]
            "n": {"sacc": len(seen), "still": len(rifle), "spray": len(spray), "xhair": len(pre[s]), "ttd": len(ttd[s]),
                  "unseen": hits_spot[s]},
            "groups": dict(a["groups"]),
        }

    # ---------- Rastro de posiciones (cada 2 s, jugadores vivos) ----------
    positions = []
    for tk in sorted(trail):
        for s, P in state.get(tk, {}).items():
            if P[5] and P[6] in SIDE:
                x, y, layer = px(P[0], P[1], P[2])
                positions.append({"p": s, "x": x, "y": y, "l": layer, "s": SIDE[P[6]], "r": rnd(tk)})

    return {"map": map_name, "layers": _layers(map_name, lower_z), "scale": ov["scale"], "players": players,
            "kills": kills, "utility": utility, "aim": aim_out, "positions": positions, "source": "demo"}


def _iqm(xs):
    """Media de la mitad central (sin el 25 % más bajo ni el 25 % más alto). Con valores que van a saltos
    (la marca de «visto» se sitúa cada 3 ticks) se mueve más suave que la mediana y aguanta igual los extremos."""
    xs = sorted(xs)
    k = len(xs) // 4
    mid = xs[k:len(xs) - k] or xs
    return round(sum(mid) / len(mid))


def _layers(map_name, lower_z):
    layers = [""]
    if lower_z is not None and radar.radar_png(map_name, "lower"):
        layers.append("lower")
    return layers


def from_gsi(events, map_name, me, my_name=None):
    """Mismos datos que analyze(), pero con lo registrado en vivo (solo tu jugador)."""
    ov = radar.overview(map_name)
    if not ov:
        raise ValueError(f"No hay radar para {map_name}")
    lower_z = ov.get("lower_max_z")

    def px(e):
        a, b = radar.to_pixel(ov, e["x"], e["y"])
        return round(a, 1), round(b, 1), ("lower" if lower_z is not None and e["z"] is not None and e["z"] < lower_z else "")

    kills, positions, shots, weapons = [], [], 0, defaultdict(int)
    for e in events:
        if e["type"] == "shots":
            shots += e["n"] or 0
            continue
        if e["x"] is None:
            continue
        x, y, layer = px(e)
        if e["type"] == "pos":
            positions.append({"p": me, "x": x, "y": y, "l": layer, "s": e["side"], "r": e["round"]})
        elif e["type"] == "kill":
            kills.append({"r": e["round"], "a": me, "ax": x, "ay": y, "al": layer, "as_": e["side"],
                          "v": None, "w": e["weapon"] or "", "hs": bool(e["hs"]), "tk": False, "t": e["ts"]})
            weapons[e["weapon"] or "?"] += 1
        elif e["type"] == "death":
            kills.append({"r": e["round"], "v": me, "vx": x, "vy": y, "vl": layer, "vs": e["side"],
                          "w": "", "hs": False, "t": e["ts"]})
    my_kills = [k for k in kills if k.get("a") == me]
    aim = {me: {"shots": shots or None, "kills": len(my_kills),
                "hs_kills": round(100 * sum(k["hs"] for k in my_kills) / len(my_kills), 1) if my_kills else None,
                "weapons": dict(weapons)}}
    return {"map": map_name, "layers": _layers(map_name, lower_z), "scale": ov["scale"],
            "players": {me: my_name or "Tú"}, "kills": kills, "utility": [], "aim": aim,
            "positions": positions, "source": "gsi"}
