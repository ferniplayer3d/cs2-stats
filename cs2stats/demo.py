"""Análisis de demos .dem de CS2 con demoparser2 (todo local)."""
import math
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .demoparse import DemoParser

from . import demoevents

TICKRATE = 64
TRADE_WINDOW = 5 * TICKRATE
# Versión del análisis de la demo (matches.demo_v). Al subirla, las partidas cuya demo sigue en disco se
# vuelven a analizar en segundo plano (importer.reanalyze)
DEMO_VERSION = 2   # 2: ADR con el daño real, tradeo solo si lo venga un compañero, Premier previo y daño por lado
UTILITY = {"hegrenade", "inferno", "molotov", "incgrenade"}
RANK_TYPES = {11: "premier", 6: "competitive", 7: "wingman"}
SIDE = {2: "T", 3: "CT"}

SCOREBOARD = ["kills_total", "deaths_total", "assists_total", "headshot_kills_total",
              "damage_total", "mvps", "score", "team_num", "team_rounds_total"]


def _sid(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).split(".")[0]
    return s if s not in ("0", "", "nan") else None


def _records(df):
    return df.to_dict("records") if df is not None and len(df) else []


def rating1(kills, deaths, rounds, mk):
    """HLTV Rating 1.0 (fórmula pública). Es el provisional: al tener la repetición se cambia por el 3.0
    (winprob.apply)."""
    if not rounds:
        return None
    kr = kills / rounds / 0.679
    sr = (rounds - deaths) / rounds / 0.317
    rmk = (mk[1] + 4 * mk[2] + 9 * mk[3] + 16 * mk[4] + 25 * mk[5]) / rounds / 1.277
    return round((kr + 0.7 * sr + rmk) / 2.7, 2)


def analyze(path, my_ids):
    path = Path(path)
    p = DemoParser(str(path))
    header = p.parse_header()
    evs = demoevents.all_events(path, p)

    def _ev(name):
        return evs.get(name, [])

    start = 0
    for ev in ("round_announce_match_start", "begin_new_match"):
        e = _ev(ev)
        if e:
            start = max(int(x["tick"]) for x in e)
            break

    ends = {}
    for r in _ev("round_end"):
        if int(r["tick"]) >= start and r.get("winner") in ("CT", "T", 2, 3):
            ends[int(r["round"])] = r
    rounds_end = [ends[k] for k in sorted(ends)]
    n_rounds = len(rounds_end)
    if n_rounds == 0:
        raise ValueError("La demo no tiene rondas jugadas")
    end_ticks = [int(r["tick"]) for r in rounds_end]
    official = sorted({int(x["tick"]) for x in _ev("round_officially_ended") if int(x["tick"]) >= start})

    def round_of(tick):
        # Las kills post-ronda cuentan para la ronda que acaba de terminar
        bounds = official if len(official) >= n_rounds - 1 else end_ticks
        return min(bisect_left(bounds, tick) + 1, n_rounds)

    # Una sola lectura por ticks (cada una recorre la demo entera) para el lado de cada jugador en cada
    # ronda, el marcador final y la economía al acabar el tiempo de compra
    win_panel = _ev("cs_win_panel_match")
    final_tick = int(win_panel[-1]["tick"]) if win_panel else end_ticks[-1] + TRADE_WINDOW
    want = {}   # ronda -> tick (fin del freezetime + 6 s, cuando ya casi nadie puede comprar)
    for t in sorted({int(x["tick"]) for x in _ev("round_freeze_end") if int(x["tick"]) >= start}):
        want.setdefault(round_of(t + 1), t + 6 * TICKRATE)
    side_ticks = {t - 1 for t in end_ticks}
    all_ticks = sorted(side_ticks | {final_tick, end_ticks[-1]} | set(want.values()))
    tick_rows = _records(p.parse_ticks(SCOREBOARD + ["current_equip_value", "crosshair_code"], ticks=all_ticks))
    by_tick = defaultdict(list)
    for row in tick_rows:
        by_tick[int(row["tick"])].append(row)

    # Lado de cada jugador en cada ronda
    side = defaultdict(dict)  # round -> steamid -> 'CT'/'T'
    tick_to_round = {t - 1: i + 1 for i, t in enumerate(end_ticks)}
    for row in (r for r in tick_rows if int(r["tick"]) in side_ticks):
        s = _sid(row["steamid"])
        if s and row["team_num"] in SIDE:
            side[tick_to_round.get(int(row["tick"]), 0)][s] = SIDE[row["team_num"]]

    # Marcador final
    sb = list(by_tick.get(final_tick, []))
    if not sb:
        sb = list(by_tick.get(end_ticks[-1], []))
    sb = [r for r in sb if r.get("team_num") in SIDE and _sid(r["steamid"])]
    players = {_sid(r["steamid"]): r for r in sb}

    me = next((s for s in my_ids if s in players), None)
    if not me:
        raise ValueError("No apareces en esta demo (ninguna de tus cuentas de Steam)")

    winners = []
    for r in rounds_end:
        w = r["winner"]
        winners.append(SIDE.get(w, w) if isinstance(w, int) else w)

    # --- Eventos de muerte ---
    deaths = [d for d in _ev("player_death") if int(d["tick"]) >= start]
    per = defaultdict(lambda: defaultdict(lambda: {"k": 0, "hs": 0, "a": 0, "d": 0, "t": 0, "dmg": 0}))
    weapons = defaultdict(lambda: [0, 0])
    opening = defaultdict(lambda: [0, 0])
    first_seen = set()
    deaths_sorted = sorted(deaths, key=lambda d: int(d["tick"]))
    for i, d in enumerate(deaths_sorted):
        tick = int(d["tick"])
        rn = round_of(tick)
        vic, att, ast = _sid(d.get("user_steamid")), _sid(d.get("attacker_steamid")), _sid(d.get("assister_steamid"))
        if not vic:
            continue
        per[rn][vic]["d"] += 1
        enemy_kill = att and att != vic and d.get("attacker_team_num") != d.get("user_team_num")
        if enemy_kill:
            per[rn][att]["k"] += 1
            if d.get("headshot"):
                per[rn][att]["hs"] += 1
            if att == me:
                w = weapons[str(d.get("weapon") or "?")]
                w[0] += 1
                w[1] += 1 if d.get("headshot") else 0
            if rn not in first_seen:
                first_seen.add(rn)
                opening[att][0] += 1
                opening[vic][1] += 1
            # ¿Tradeo? El asesino muere poco después a manos de un compañero de la víctima (no vale que muera
            # por la bomba, una caída o un compañero suyo)
            for d2 in deaths_sorted[i + 1:]:
                if int(d2["tick"]) - tick > TRADE_WINDOW:
                    break
                k2 = _sid(d2.get("attacker_steamid"))
                if (_sid(d2.get("user_steamid")) == att and k2 and k2 != att
                        and d2.get("attacker_team_num") == d.get("user_team_num")):
                    per[rn][vic]["t"] = 1
                    break
        if ast and ast != vic:
            per[rn][ast]["a"] += 1

    # --- Daño real (limitado a la vida que le quedaba a la víctima) ---
    hp = defaultdict(lambda: 100)  # (ronda, víctima) -> vida
    hurts = []  # (ronda, atacante, daño, arma)
    for h in sorted(_ev("player_hurt"), key=lambda x: int(x["tick"])):
        if int(h["tick"]) < start:
            continue
        a, v = _sid(h.get("attacker_steamid")), _sid(h.get("user_steamid"))
        rn = round_of(int(h["tick"]))
        real = min(int(h.get("dmg_health") or 0), hp[(rn, v)])
        hp[(rn, v)] = max(int(h.get("health") or 0), 0)
        if a and a != v and h.get("attacker_team_num") != h.get("user_team_num"):
            hurts.append((rn, a, real, h.get("weapon")))

    util = defaultdict(int)
    dmg = defaultdict(int)                       # daño real a rivales (el ADR, como HLTV: sin pasar de la vida)
    dmg_side = defaultdict(lambda: defaultdict(int))
    for rn, a, real, w in hurts:
        if w in UTILITY:
            util[a] += real
        if "c4" not in str(w or ""):             # la explosión de la bomba no es daño del jugador
            dmg[a] += real
            dmg_side[a][side.get(rn, {}).get(a)] += real
    flashed = defaultdict(int)
    for b in _ev("player_blind"):
        tick = int(b["tick"])
        if tick < start or (b.get("blind_duration") or 0) < 1.0:
            continue
        a, v = _sid(b.get("attacker_steamid")), _sid(b.get("user_steamid"))
        sides = side.get(round_of(tick), {})
        if a and v and a != v and sides.get(a) and sides.get(a) != sides.get(v):
            flashed[a] += 1

    ranks = {}
    rank_type = None
    for r in _ev("rank_update"):
        s = _sid(r.get("user_steamid"))
        ranks[s] = (r.get("rank_old"), r.get("rank_new"))
        rank_type = r.get("rank_type_id")

    # --- Stats por jugador ---
    my_team_final = players[me]["team_num"]
    out_players = []
    my = None
    for s, r in players.items():
        mk = defaultdict(int)
        kast = 0
        for rn in range(1, n_rounds + 1):
            x = per[rn].get(s) if s in per[rn] else {"k": 0, "hs": 0, "a": 0, "d": 0, "t": 0}
            if x["k"]:
                mk[min(x["k"], 5)] += 1
            if x["k"] or x["a"] or not x["d"] or x["t"]:
                kast += 1
        kills, dths = int(r["kills_total"]), int(r["deaths_total"])
        # Daño real (el del marcador suma también lo que pasa de la vida que le quedaba al rival: ~0,6 % más)
        damage = dmg.get(s, int(r["damage_total"] or 0)) if hurts else int(r["damage_total"] or 0)
        n_t = sum(1 for rn in range(1, n_rounds + 1) if side[rn].get(s) == "T")
        n_ct = sum(1 for rn in range(1, n_rounds + 1) if side[rn].get(s) == "CT")
        row = {
            "steamid": s, "name": r.get("name"), "is_me": int(s == me),
            "my_team": int(r["team_num"] == my_team_final),
            "kills": kills, "deaths": dths, "assists": int(r["assists_total"]),
            "hs_kills": int(r["headshot_kills_total"]), "damage": damage,
            "adr": round(damage / n_rounds, 1),
            "kast": round(100 * kast / n_rounds, 1),
            "rating": rating1(kills, dths, n_rounds, mk),
            "mvps": int(r.get("mvps") or 0),
            "premier": (ranks.get(s) or (None, None))[1] or None,
            "premier_old": (ranks.get(s) or (None, None))[0] or None,
            "k2": mk[2], "k3": mk[3], "k4": mk[4], "k5": mk[5],
            "rounds_t": n_t, "rounds_ct": n_ct,
            "dmg_t": dmg_side[s].get("T", 0), "dmg_ct": dmg_side[s].get("CT", 0),
            # su mira (Binds → Miras): la última que tuvo en la demo
            "crosshair": next((str(x.get("crosshair_code")) for x in reversed(tick_rows) if _sid(x.get("steamid")) == s
                               and str(x.get("crosshair_code") or "").startswith("CS")), ""),
            "_mk": mk, "_kast": kast,
        }
        out_players.append(row)
        if s == me:
            my = row

    my_score = int(players[me]["team_rounds_total"])
    enemy = [int(r["team_rounds_total"]) for r in sb if r["team_num"] != my_team_final]
    enemy_score = enemy[0] if enemy else 0

    rounds = []
    for i in range(n_rounds):
        rn = i + 1
        ms = side[rn].get(me)
        x = per[rn].get(me, {"k": 0, "hs": 0, "d": 0})
        rounds.append({
            "num": rn, "my_side": ms, "winner_side": winners[i],
            "won": (1 if winners[i] == ms else 0) if ms else None,
            "kills": x["k"], "hs": x["hs"], "damage": None, "died": 1 if x["d"] else 0,
            "reason": rounds_end[i].get("reason"),
        })

    # Daño por ronda (para mí)
    for r in rounds:
        r["damage"] = 0
    for rn, a, real, w in hurts:
        if a == me:
            rounds[rn - 1]["damage"] += real

    # Economía: valor del equipo de cada jugador al acabar el tiempo de compra de cada ronda
    # (fin del freezetime + 6 s, cuando ya casi nadie puede comprar)
    for r in rounds:
        r.update(my_equip=None, team_equip=None, enemy_equip=None)
    try:
        for rn, t in want.items():
            rows_t = [x for x in by_tick.get(t, []) if x.get("team_num") in SIDE and _sid(x["steamid"])]
            mine = next((x for x in rows_t if _sid(x["steamid"]) == me), None)
            if not mine or not (1 <= rn <= len(rounds)):
                continue
            team = [int(x["current_equip_value"] or 0) for x in rows_t if x["team_num"] == mine["team_num"]]
            enemy = [int(x["current_equip_value"] or 0) for x in rows_t if x["team_num"] != mine["team_num"]]
            rounds[rn - 1].update(my_equip=int(mine["current_equip_value"] or 0),
                                  team_equip=round(sum(team) / len(team)) if team else None,
                                  enemy_equip=round(sum(enemy) / len(enemy)) if enemy else None)
    except Exception as e:
        print("[demo] sin datos de economía:", e)

    # Precisión por arma: disparos tuyos y los que dieron a un enemigo (un impacto por bala y víctima)
    # player_hurt da el arma "base" (M4A1-S -> m4a1, USP-S -> hkp2000...), así que cada impacto
    # se apunta al último arma con la que disparaste
    shots, hit_set, my_fires = defaultdict(int), set(), []
    for f in _ev("weapon_fire"):
        if int(f["tick"]) >= start and _sid(f.get("user_steamid")) == me:
            w = _wname(f.get("weapon"))
            if _is_gun(w):
                shots[w] += 1
                my_fires.append((int(f["tick"]), w))
    my_fires.sort()
    fire_ticks = [t for t, _ in my_fires]
    for h in _ev("player_hurt"):
        t = int(h["tick"])
        if (t >= start and _sid(h.get("attacker_steamid")) == me
                and h.get("attacker_team_num") != h.get("user_team_num") and _is_gun(_wname(h.get("weapon")))):
            i = bisect_left(fire_ticks, t + 1) - 1
            if i >= 0 and t - fire_ticks[i] <= TICKRATE:
                hit_set.add((my_fires[i][1], t, _sid(h.get("user_steamid"))))
    hits = defaultdict(int)
    for w, _, _ in hit_set:
        hits[w] += 1

    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    # Fecha real de la partida: viene en el .dem.info que CS2 (o la app) guarda junto a la demo
    info = Path(str(path) + ".info")
    if info.exists():
        try:
            from . import proto
            t = proto.match_info(info.read_bytes()).get("matchtime")
            if t:
                mtime = datetime.fromtimestamp(t).isoformat(timespec="seconds")
        except Exception:
            pass
    po, pn = ranks.get(me, (None, None))
    match = {
        "map": header.get("map_name"),
        "mode": RANK_TYPES.get(rank_type, "unknown"),
        "played_at": mtime, "ended_at": mtime,
        "my_steamid": me, "my_name": my["name"],
        "my_score": my_score, "enemy_score": enemy_score,
        "result": "W" if my_score > enemy_score else "L" if my_score < enemy_score else "T",
        "rounds": n_rounds,
        "kills": my["kills"], "deaths": my["deaths"], "assists": my["assists"],
        "hs_kills": my["hs_kills"], "damage": my["damage"], "demo_v": DEMO_VERSION,
        "utility_damage": util.get(me, 0), "enemies_flashed": flashed.get(me, 0),
        "mvps": my["mvps"], "score": int(players[me].get("score") or 0),
        "kast_rounds": my["_kast"],
        "k2": my["_mk"][2], "k3": my["_mk"][3], "k4": my["_mk"][4], "k5": my["_mk"][5],
        "opening_kills": opening[me][0], "opening_deaths": opening[me][1],
        "rating": my["rating"],
        "premier_old": po if rank_type == 11 and po else None,
        "premier_new": pn if rank_type == 11 and pn else None,
    }
    for r in out_players:
        r.pop("_mk"), r.pop("_kast")
    return {"match": match, "players": out_players, "rounds": rounds,
            "weapons": [{"weapon": w, "kills": weapons[w][0] if w in weapons else 0,
                         "hs": weapons[w][1] if w in weapons else 0,
                         "shots": shots.get(w) if _is_gun(w) else None,
                         "hits": min(hits.get(w, 0), shots.get(w, 0)) if _is_gun(w) else None}
                        for w in sorted(set(weapons) | set(shots))]}


NOT_GUNS = ("knife", "bayonet", "grenade", "flashbang", "molotov", "decoy", "c4", "taser", "inferno", "world", "?")


def _wname(w):
    return str(w or "?").replace("weapon_", "")


def _is_gun(w):
    return not any(x in w for x in NOT_GUNS)
