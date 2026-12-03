"""Repetición 2D de una partida a partir de su demo.

Se lee la demo una vez y se guarda comprimida en data/replays/<id>.json.gz (unos MB), así el replay
sigue disponible aunque la demo se borre por antigüedad.

Por cada ronda (desde que empieza el tiempo de compra hasta que acaba oficialmente):
- jugadores cada STEP ticks (16 por segundo): posición, mirada, vida, armadura, arma, flags, dinero
- inventario cada medio segundo (solo cuando cambia)
- trayectorias de granadas y sus efectos (humo, fuego, flash, HE, señuelo)
- kills, disparos (trazadores), cegados y bomba (recogida, caída, plantada, desactivada, explotada)
"""
import gzip
import json
import math
import threading
from collections import OrderedDict, defaultdict
from pathlib import Path

from .config import DATA_DIR

VERSION = 1
STEP = 4                 # ticks entre muestras (64 tick -> 16 por segundo; el navegador interpola)
INV_STEP = 32            # inventario cada medio segundo
NADE_STEP = 2
TICKRATE = 64
CACHE_DIR = DATA_DIR / "replays"
CACHE_DIR.mkdir(exist_ok=True)
SIDE = {2: "T", 3: "CT"}
_build_lock = threading.Lock()
_mem = OrderedDict()     # replays cargados (los 2 últimos)
status = {}              # match_id -> "building" | "error: ..."

# Nombre que da la demo -> nombre interno (el de los iconos)
_NAMES = {
    "ak-47": "ak47", "m4a1-s": "m4a1_silencer", "m4a4": "m4a1", "awp": "awp", "desert eagle": "deagle",
    "usp-s": "usp_silencer", "p2000": "hkp2000", "glock-18": "glock", "dual berettas": "elite", "five-seven": "fiveseven",
    "tec-9": "tec9", "cz75-auto": "cz75a", "r8 revolver": "revolver", "p250": "p250", "mp9": "mp9", "mac-10": "mac10",
    "mp7": "mp7", "mp5-sd": "mp5sd", "ump-45": "ump45", "p90": "p90", "pp-bizon": "bizon", "famas": "famas",
    "galil ar": "galilar", "sg 553": "sg556", "aug": "aug", "ssg 08": "ssg08", "scar-20": "scar20", "g3sg1": "g3sg1",
    "nova": "nova", "xm1014": "xm1014", "mag-7": "mag7", "sawed-off": "sawedoff", "m249": "m249", "negev": "negev",
    "zeus x27": "taser", "flashbang": "flashbang", "smoke grenade": "smokegrenade", "high explosive grenade": "hegrenade",
    "molotov": "molotov", "incendiary grenade": "incgrenade", "decoy grenade": "decoy", "c4 explosive": "c4",
}
UTILITY = {"flashbang", "smokegrenade", "hegrenade", "molotov", "incgrenade", "decoy"}
NADE_KIND = {"CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash", "CHEGrenadeProjectile": "he",
             "CMolotovProjectile": "molotov", "CDecoyProjectile": "decoy"}


def weapon_key(name):
    if name is None or (isinstance(name, float) and math.isnan(name)):
        return None
    n = str(name).strip()
    low = n.lower().replace("weapon_", "")
    if low in _NAMES:
        return _NAMES[low]
    if "knife" in low or "bayonet" in low or "karambit" in low or "dagger" in low:
        return "knife"
    return low.replace(" ", "").replace("-", "")


def _sid(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).split(".")[0]
    return s if s not in ("0", "", "nan") else None


def _num(v, d=0):
    try:
        f = float(v)
        return d if math.isnan(f) else f
    except (TypeError, ValueError):
        return d


def cache_path(match_id):
    return CACHE_DIR / f"{int(match_id)}.json.gz"


def available(match_id):
    p = cache_path(match_id)
    if p.exists():
        try:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                head = f.read(200)
            if f'"version": {VERSION}' in head:
                return True
        except Exception:
            pass
    return False


def build(match_id, demo_path, map_name, my_steamid):
    """Lee la demo y guarda el replay. Tarda unos segundos."""
    from demoparser2 import DemoParser
    from . import demoevents, radar
    from .heat import _start_tick

    ov = radar.overview(map_name)
    if not ov:
        raise ValueError(f"No hay radar para {map_name}")
    lower_z = ov.get("lower_max_z")

    def px(x, y, z=None):
        a, b = radar.to_pixel(ov, x, y)
        lw = 1 if lower_z is not None and z is not None and z < lower_z else 0
        return round(a, 1), round(b, 1), lw

    p = DemoParser(str(demo_path))
    evs = demoevents.all_events(demo_path, p)   # una sola lectura de la demo para todos los eventos
    start = _start_tick(evs)

    def ev(name, **kw):
        return [r for r in evs.get(name, []) if int(r["tick"]) >= start]

    # ---------- Rondas ----------
    freeze = sorted({int(r["tick"]) for r in ev("round_freeze_end")})
    rstart = sorted({int(r["tick"]) for r in ev("round_start")} | {start})
    offend = sorted({int(r["tick"]) for r in ev("round_officially_ended")})
    rend = sorted(ev("round_end"), key=lambda r: int(r["tick"]))
    last_tick = 0
    rounds = []
    for i, fe in enumerate(freeze):
        st = max([t for t in rstart if t <= fe] or [fe - 15 * TICKRATE])
        nxt = freeze[i + 1] if i + 1 < len(freeze) else None
        ends = [t for t in offend if t > fe and (nxt is None or t < nxt)]
        re_ = [r for r in rend if int(r["tick"]) > fe and (nxt is None or int(r["tick"]) < nxt)]
        if not re_:
            continue  # ronda sin final (desconexión, fin de partida a medias)
        end_round = int(re_[0]["tick"])
        en = ends[0] if ends else min(end_round + 5 * TICKRATE, (nxt or end_round + 5 * TICKRATE) - 1)
        w = re_[0].get("winner")
        rounds.append({"n": len(rounds) + 1, "start": st, "freeze_end": fe, "end_tick": end_round, "end": en,
                       "winner": SIDE.get(w, w) if isinstance(w, (int, float)) else w,
                       "reason": re_[0].get("reason")})
        last_tick = max(last_tick, en)
    if not rounds:
        raise ValueError("La demo no tiene rondas completas")

    # ---------- Jugadores (una sola lectura de toda la partida) ----------
    ticks = sorted({t for r in rounds for t in range(r["start"], r["end"] + 1, STEP)})
    fields = ["X", "Y", "Z", "yaw", "health", "armor_value", "has_helmet", "has_defuser", "is_alive", "team_num",
              "active_weapon_name", "balance", "flash_duration", "is_defusing"]
    df = p.parse_ticks(fields, ticks=ticks)
    names, weapons, widx = {}, [], {}

    def wi(name):
        k = weapon_key(name)
        if k is None:
            return -1
        if k not in widx:
            widx[k] = len(weapons)
            weapons.append(k)
        return widx[k]

    # Por columnas (no fila a fila): cada valor se calcula una vez por fila de la demo y luego cada ronda
    # y jugador toma sus filas por índice. Mismo resultado que antes, varias veces más rápido.
    col = lambda c: df[c].tolist() if c in df.columns else [None] * len(df)   # noqa: E731
    sid_of = {v: _sid(v) for v in df["steamid"].unique().tolist()}
    keep = [i for i, (s, tm) in enumerate(zip(df["steamid"].tolist(), col("team_num"))) if sid_of.get(s) and tm in SIDE]
    sub = df.iloc[keep]
    R_tick = sub["tick"].astype("int64").to_numpy()
    R_sid = [sid_of[v] for v in sub["steamid"].tolist()]
    for s, n in zip(R_sid, sub["name"].tolist() if "name" in sub.columns else [None] * len(sub)):
        names[s] = n
    df = sub
    import pandas as pd

    def numcol(c):   # como _num() pero por columnas: número, y 0 si falta
        if c not in df.columns:
            return [0] * len(df)
        return pd.to_numeric(df[c], errors="coerce").astype("float64").fillna(0.0).tolist()
    nums = {c: numcol(c) for c in ("X", "Y", "Z", "yaw", "health", "armor_value", "flash_duration", "balance")}
    R_x, R_y, R_lw = [], [], []
    for x, y, z in zip(nums["X"], nums["Y"], nums["Z"]):
        a, b, lw = px(x, y, z)
        R_x.append(a); R_y.append(b); R_lw.append(lw)
    R_r = [int(round(v)) for v in nums["yaw"]]
    R_h = [int(v) for v in nums["health"]]
    R_a = [int(v) for v in nums["armor_value"]]
    R_m = [int(v) for v in nums["balance"]]
    R_f = [(1 if (bool(al) and h > 0) else 0) | (2 if hm else 0) | (4 if dk else 0) | (8 if df_ else 0) | (16 if lw else 0)
           | (32 if fd > 0.5 else 0)
           for al, h, hm, dk, df_, lw, fd in zip(col("is_alive"), nums["health"], col("has_helmet"), col("has_defuser"),
                                                 col("is_defusing"), R_lw, nums["flash_duration"])]
    R_team = col("team_num")
    R_wname = col("active_weapon_name")
    # tick -> {jugador: fila}: conserva el orden de aparición en cada tick y, si se repite, gana la última fila
    samples = defaultdict(dict)
    for i, (t, s) in enumerate(zip(R_tick.tolist(), R_sid)):
        samples[t][s] = i
    wmap = {}   # nombre del arma -> índice (se asigna en el mismo orden que antes)

    def wcode(name):
        k = wmap.get(name)
        if k is None:
            k = wmap[name] = wi(name)
        return k

    inv_ticks = sorted({t for r in rounds for t in range(r["freeze_end"] - 2 * TICKRATE, r["end"] + 1, INV_STEP)})
    inv = defaultdict(dict)
    try:
        idf = p.parse_ticks(["inventory", "team_num"], ticks=inv_ticks)
        for t, s, tm, items in zip(idf["tick"].tolist(), idf["steamid"].tolist(), idf["team_num"].tolist(),
                                   idf["inventory"].tolist()):
            s = _sid(s)
            if s and tm in SIDE:
                inv[int(t)][s] = [wi(x) for x in (items or [])]
    except Exception as e:
        print("[replay] sin inventario:", e)

    # ---------- Eventos ----------
    deaths = ev("player_death", player=["team_num"])
    fires = ev("weapon_fire")
    blinds = ev("player_blind")
    bomb = []
    for name, kind in (("bomb_pickup", "pickup"), ("bomb_dropped", "drop"), ("bomb_planted", "plant"),
                       ("bomb_defused", "defuse"), ("bomb_exploded", "explode"), ("bomb_begindefuse", "begindefuse"),
                       ("bomb_beginplant", "beginplant")):
        for e in ev(name):
            bomb.append({"t": int(e["tick"]), "k": kind, "p": _sid(e.get("user_steamid")), "site": e.get("site")})
    effects = []
    for name, kind in (("smokegrenade_detonate", "smoke"), ("inferno_startburn", "molotov"), ("flashbang_detonate", "flash"),
                       ("hegrenade_detonate", "he"), ("decoy_started", "decoy")):
        for e in ev(name):
            if e.get("x") is None:
                continue
            x, y, lw = px(_num(e["x"]), _num(e["y"]), _num(e.get("z")))
            effects.append({"k": kind, "t": int(e["tick"]), "id": e.get("entityid"), "x": x, "y": y, "l": lw,
                            "p": _sid(e.get("user_steamid"))})
    ends = {}
    for name in ("smokegrenade_expired", "inferno_expire", "decoy_detonate"):
        for e in ev(name):
            ends.setdefault((name, e.get("entityid")), []).append(int(e["tick"]))
    for fx in effects:
        key = {"smoke": "smokegrenade_expired", "molotov": "inferno_expire", "decoy": "decoy_detonate"}.get(fx["k"])
        if key:
            later = [t for t in ends.get((key, fx["id"]), []) if t >= fx["t"]]
            fx["end"] = min(later) if later else fx["t"] + {"smoke": 20, "molotov": 7, "decoy": 15}[fx["k"]] * TICKRATE
        else:
            fx["end"] = fx["t"] + (TICKRATE // 2 if fx["k"] == "flash" else TICKRATE)
        fx.pop("id", None)

    # Trayectorias de granadas (solo proyectiles en vuelo)
    nades = []
    try:
        g = p.parse_grenades()
        g = g[g["grenade_type"].isin(list(NADE_KIND)) & g["x"].notna()]
        g = g[g["tick"] >= start]
        for (eid, gtype), grp in g.groupby(["grenade_entity_id", "grenade_type"]):
            grp = grp.sort_values("tick")
            cur, prev = [], None
            for row in grp.itertuples(index=False):
                t = int(row.tick)
                if prev is not None and t - prev > TICKRATE:
                    nades.append((gtype, cur))
                    cur = []
                cur.append(row)
                prev = t
            if cur:
                nades.append((gtype, cur))
    except Exception as e:
        print("[replay] sin granadas:", e)
        nades = []
    nade_list = []
    for gtype, pts in nades:
        path = []
        for i, row in enumerate(pts):
            if i % NADE_STEP and i != len(pts) - 1:
                continue
            x, y, lw = px(float(row.x), float(row.y), float(row.z))
            path.append([int(row.tick), x, y])
        if len(path) >= 2:
            nade_list.append({"k": NADE_KIND[gtype], "p": _sid(pts[0].steamid), "t0": path[0][0], "t1": path[-1][0],
                              "path": path})

    # Disparos (trazadores): el arma de cada uno se calcula una sola vez, no una vez por ronda
    no_tracer = UTILITY | {"knife", "c4"}
    all_shots = []
    for f in fires:
        w = weapon_key(f.get("weapon"))
        if w not in no_tracer:
            all_shots.append({"t": int(f["tick"]), "p": _sid(f.get("user_steamid")), "w": w})

    # ---------- Montaje por ronda ----------
    out_rounds = []
    score = {"CT": 0, "T": 0}
    for rd in rounds:
        rt = [t for t in range(rd["start"], rd["end"] + 1, STEP)]
        present = []
        for t in rt:
            for s in samples.get(t, {}):
                if s not in present:
                    present.append(s)
        side_of = {}
        ft = rd["freeze_end"] - (rd["freeze_end"] - rd["start"]) % STEP
        for s in present:
            i = samples.get(ft, {}).get(s)
            if i is None:
                i = next((samples[t][s] for t in rt if s in samples.get(t, {})), None)
            side_of[s] = SIDE.get(R_team[i]) if i is not None else None
        present.sort(key=lambda s: (side_of.get(s) or "Z", (names.get(s) or "").lower()))
        players = []
        for s in present:
            # fila de cada tick; si falta, la última vista en esta ronda; -1 si aún no había ninguna
            idx, last = [], -1
            for t in rt:
                i = samples.get(t, {}).get(s)
                if i is not None:
                    last = i
                idx.append(last)
            xs = [R_x[i] if i >= 0 else None for i in idx]
            ys = [R_y[i] if i >= 0 else None for i in idx]
            rs = [R_r[i] if i >= 0 else 0 for i in idx]
            hs = [R_h[i] if i >= 0 else 0 for i in idx]
            ars = [R_a[i] if i >= 0 else 0 for i in idx]
            ws = [wcode(R_wname[i]) if i >= 0 else -1 for i in idx]
            fl = [R_f[i] if i >= 0 else 0 for i in idx]
            mn = [R_m[i] if i >= 0 else 0 for i in idx]
            # inventario solo cuando cambia
            invs, prev = [], None
            for t in range(rd["freeze_end"] - 2 * TICKRATE, rd["end"] + 1, INV_STEP):
                cur = inv.get(t, {}).get(s)
                if cur is not None and cur != prev:
                    invs.append([t, cur])
                    prev = cur
            players.append({"id": s, "name": names.get(s), "side": side_of.get(s), "me": s == my_steamid,
                            "x": xs, "y": ys, "r": rs, "h": hs, "a": ars, "w": ws, "f": fl, "m": mn, "inv": invs})

        lo, hi = rd["start"], rd["end"]
        kills = []
        for d in deaths:
            t = int(d["tick"])
            if lo <= t <= hi:
                kills.append({"t": t, "a": _sid(d.get("attacker_steamid")), "v": _sid(d.get("user_steamid")),
                              "as": _sid(d.get("assister_steamid")), "w": weapon_key(d.get("weapon")),
                              "hs": bool(d.get("headshot")), "wb": int(_num(d.get("penetrated"))) > 0,
                              "ns": bool(d.get("noscope")), "smk": bool(d.get("thrusmoke")), "bl": bool(d.get("attackerblind")),
                              "tk": d.get("attacker_team_num") == d.get("user_team_num") and d.get("attacker_steamid") != d.get("user_steamid")})
        shots = [dict(s) for s in all_shots if lo <= s["t"] <= hi]
        bl = [{"t": int(b["tick"]), "v": _sid(b.get("user_steamid")), "d": round(_num(b.get("blind_duration")), 2)}
              for b in blinds if lo <= int(b["tick"]) <= hi and _num(b.get("blind_duration")) > 0.3]
        out_rounds.append({
            "n": rd["n"], "start": lo, "freeze_end": rd["freeze_end"], "end_tick": rd["end_tick"], "end": hi, "step": STEP,
            "winner": rd["winner"], "reason": rd["reason"], "score_before": dict(score),
            "players": players, "kills": kills, "shots": shots, "blinds": bl,
            "bomb": [b for b in bomb if lo <= b["t"] <= hi],
            "effects": [fx for fx in effects if lo <= fx["t"] <= hi],
            "nades": [n for n in nade_list if lo <= n["t0"] <= hi],
        })
        if rd["winner"] in score:
            score[rd["winner"]] += 1

    data = {"version": VERSION, "match_id": int(match_id), "map": map_name, "tickrate": TICKRATE,
            "layers": [""] + (["lower"] if lower_z is not None and radar.radar_png(map_name, "lower") else []),
            "me": my_steamid, "weapons": weapons, "rounds": out_rounds}
    tmp = cache_path(match_id).with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as f:
        f.write(json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace('{"version":', '{"version": ', 1))
    tmp.replace(cache_path(match_id))
    _mem.pop(int(match_id), None)
    return data


def load(match_id):
    mid = int(match_id)
    if mid in _mem:
        _mem.move_to_end(mid)
        return _mem[mid]
    with gzip.open(cache_path(mid), "rt", encoding="utf-8") as f:
        data = json.load(f)
    _mem[mid] = data
    while len(_mem) > 2:
        _mem.popitem(last=False)
    return data


def ensure(match_id):
    """Construye el replay si hace falta (desde la demo, si sigue en disco). Devuelve True si está listo."""
    from . import db
    if available(match_id):
        return True
    m = db.q1("SELECT id, map, my_steamid, demo_file FROM matches WHERE id=?", (match_id,))
    if not m or not m["demo_file"] or not Path(m["demo_file"]).exists():
        return False
    with _build_lock:
        if available(match_id):
            return True
        status[match_id] = "building"
        try:
            build(match_id, m["demo_file"], m["map"], m["my_steamid"])
            status.pop(match_id, None)
            return True
        except Exception as e:
            status[match_id] = f"error: {e}"
            raise


def ensure_async(match_id):
    if available(match_id) or status.get(match_id) == "building":
        return
    status[match_id] = "building"

    def run():
        try:
            ensure(match_id)
        except Exception as e:
            print("[replay]", match_id, e)
    threading.Thread(target=run, daemon=True, name=f"replay-{match_id}").start()


def summary(match_id):
    """Lo necesario para la lista de rondas, sin los fotogramas."""
    from . import radar
    d = load(match_id)
    ov = radar.overview(d["map"]) or {}
    return {"match_id": d["match_id"], "map": d["map"], "layers": d["layers"], "me": d["me"], "weapons": d["weapons"],
            "tickrate": d["tickrate"], "scale": ov.get("scale", 5.0),
            "rounds": [{"n": r["n"], "winner": r["winner"], "reason": r["reason"], "score_before": r["score_before"],
                        "start": r.get("start"), "end": r.get("end"),
                        "my_side": next((p["side"] for p in r["players"] if p["me"]), None),
                        "kills": len([k for k in r["kills"] if not k["tk"]]),
                        "my_kills": len([k for k in r["kills"] if k["a"] == d["me"] and not k["tk"]]),
                        "dur": round((r["end_tick"] - r["freeze_end"]) / d["tickrate"])} for r in d["rounds"]]}


def round_data(match_id, n):
    d = load(match_id)
    r = next((r for r in d["rounds"] if r["n"] == n), None)
    if r is None:
        raise KeyError(n)
    return r
