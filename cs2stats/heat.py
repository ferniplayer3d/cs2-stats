"""Datos espaciales y de puntería de una demo: mapas de calor y análisis de aim."""
import math
import statistics
from collections import defaultdict

from demoparser2 import DemoParser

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
STILL_SPEED = 75        # u/s: por debajo, la mayoría de armas disparan con precisión completa
BURST_GAP = 26          # ticks (~0,4 s) sin disparar = el siguiente disparo es "primera bala"
CROSSHAIR_LEAD = 16     # ticks (~250 ms) antes del primer impacto se mide la mira
EYE = 64.0


def _sid(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).split(".")[0]
    return s if s not in ("0", "", "nan") else None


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
        k = {"r": rnd(d["tick"]), "v": v, "vx": vx, "vy": vy, "vl": vl,
             "vs": SIDE.get(d.get("user_team_num")), "w": str(d.get("weapon") or ""), "hs": bool(d.get("headshot")),
             "t": int(d["tick"])}
        if a and a != v and d.get("attacker_X") is not None and not (isinstance(d["attacker_X"], float) and math.isnan(d["attacker_X"])):
            players.setdefault(a, d.get("attacker_name"))
            ax, ay, al = px(d["attacker_X"], d["attacker_Y"], d["attacker_Z"])
            k.update(a=a, ax=ax, ay=ay, al=al, as_=SIDE.get(d.get("attacker_team_num")),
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
    fires = sorted((f for f in ev("weapon_fire", player=["velocity_X", "velocity_Y", "team_num"]) if _gun(f.get("weapon"))),
                   key=lambda f: int(f["tick"]))
    gun_hurts = [h for h in hurts if _gun(h.get("weapon")) and h.get("attacker_team_num") != h.get("user_team_num")
                 and _sid(h.get("attacker_steamid"))]
    hit_ticks = defaultdict(list)
    for h in gun_hurts:
        hit_ticks[_sid(h["attacker_steamid"])].append(int(h["tick"]))
    for v in hit_ticks.values():
        v.sort()

    aim = defaultdict(lambda: {"shots": 0, "hits": 0, "hs_hits": 0, "groups": defaultdict(int),
                               "first": 0, "first_hit": 0, "first_still": 0, "ttk": [], "xhair": []})
    last_fire = {}
    import bisect
    for f in fires:
        sid = _sid(f.get("user_steamid"))
        if not sid:
            continue
        t = int(f["tick"])
        a = aim[sid]
        a["shots"] += 1
        w = str(f.get("weapon") or "")
        if t - last_fire.get(sid, -10**9) > BURST_GAP and not any(s in w for s in SHOTGUNS):
            a["first"] += 1
            ht = hit_ticks.get(sid, [])
            i = bisect.bisect_left(ht, t)
            if i < len(ht) and ht[i] - t <= 2:
                a["first_hit"] += 1
            sp = math.hypot(f.get("user_velocity_X") or 0, f.get("user_velocity_Y") or 0)
            if sp < STILL_SPEED:
                a["first_still"] += 1
        last_fire[sid] = t
    for h in gun_hurts:
        a = aim[_sid(h["attacker_steamid"])]
        a["hits"] += 1
        g = str(h.get("hitgroup") or "")
        group = ("head" if g == "head" else "chest" if g in ("chest", "neck") else "stomach" if g == "stomach"
                 else "arms" if "arm" in g else "legs" if "leg" in g else "other")
        a["groups"][group] += 1
        if group == "head":
            a["hs_hits"] += 1

    # Duelos: primer impacto de A sobre V en una ronda -> TTK y colocación de mira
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

    samples = []
    for (att, vic), ts in first_hit.items():
        for t in ts:
            samples.append((att, vic, t - CROSSHAIR_LEAD))
    # Una sola lectura por ticks (cada una recorre la demo entera): mira antes de cada duelo + rastro cada 2 s
    want = sorted({s[2] for s in samples})
    trail = set(range(start, max(k["t"] for k in kills) + 1, 2 * TICKRATE)) if kills else set()
    tick_rows = None
    if want or trail:
        try:
            tick_rows = _rec(p.parse_ticks(["X", "Y", "Z", "pitch", "yaw", "is_alive", "team_num", "total_rounds_played"],
                                           ticks=sorted(set(want) | trail)))
        except Exception:
            tick_rows = None
    if samples:
        want_set = set(want)
        pos = defaultdict(dict)
        for r in tick_rows or []:
            if int(r["tick"]) in want_set:
                pos[int(r["tick"])][_sid(r["steamid"])] = r
        if tick_rows is None:
            pos = {}
        for att, vic, t in samples:
            A, V = pos.get(t, {}).get(att), pos.get(t, {}).get(vic)
            if not A or not V or not A.get("is_alive") or not V.get("is_alive"):
                continue
            dx, dy, dz = V["X"] - A["X"], V["Y"] - A["Y"], (V["Z"] + EYE) - (A["Z"] + EYE)
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            if dist < 1:
                continue
            pr, yr = math.radians(A["pitch"]), math.radians(A["yaw"])
            vx, vy, vz = math.cos(pr) * math.cos(yr), math.cos(pr) * math.sin(yr), -math.sin(pr)
            cos = max(-1.0, min(1.0, (vx * dx + vy * dy + vz * dz) / dist))
            aim[att]["xhair"].append(math.degrees(math.acos(cos)))

    aim_out = {}
    for sid, a in aim.items():
        if not a["shots"]:
            continue
        aim_out[sid] = {
            "shots": a["shots"], "hits": a["hits"],
            "acc": round(100 * min(a["hits"], a["shots"]) / a["shots"], 1),
            "hs_hits": round(100 * a["hs_hits"] / a["hits"], 1) if a["hits"] else None,
            "first_acc": round(100 * a["first_hit"] / a["first"], 1) if a["first"] else None,
            "still": round(100 * a["first_still"] / a["first"], 1) if a["first"] else None,
            # TTK solo de duelos de varias balas; los de un disparo van aparte
            "ttk": round(statistics.median([t for t in a["ttk"] if t > 0])) if any(t > 0 for t in a["ttk"]) else None,
            "onetap": round(100 * sum(1 for t in a["ttk"] if t == 0) / len(a["ttk"])) if a["ttk"] else None,
            "xhair": round(statistics.median(a["xhair"]), 1) if a["xhair"] else None,
            "groups": dict(a["groups"]),
        }

    # ---------- Rastro de posiciones (cada 2 s, jugadores vivos) ----------
    positions = []
    if kills:
        rows = [r for r in tick_rows or [] if int(r["tick"]) in trail]
        for r in rows:
            sid = _sid(r.get("steamid"))
            if not sid or not r.get("is_alive") or r.get("team_num") not in SIDE:
                continue
            x, y, layer = px(r["X"], r["Y"], r["Z"])
            positions.append({"p": sid, "x": x, "y": y, "l": layer, "s": SIDE[r["team_num"]], "r": rnd(r["tick"])})

    return {"map": map_name, "layers": _layers(map_name, lower_z), "scale": ov["scale"], "players": players,
            "kills": kills, "utility": utility, "aim": aim_out, "positions": positions, "source": "demo"}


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
