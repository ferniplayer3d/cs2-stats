"""Practicar dónde te matan (Mapas → Dónde te matan).

Junta tus muertes de las demos por sitio (tu callout y el del rival que te mató) y, para cada sitio que se
repite, prepara la línea de consola para tu propio servidor: te lleva a donde estabas mirando hacia donde estaba
el rival y pone un bot quieto en su sitio. Así practicas ese ángulo antes de que vuelva a pasar.

Las posiciones salen de los mapas de calor de cada demo (cs2stats/heat.py, en píxeles del radar). Las demos
nuevas guardan también la altura; para las antiguas la altura se saca de un mapa de alturas por casilla
(tabla map_heights) hecho con los disparos y muertes de las demos que siguen en el disco, tus datos en vivo y
los lineups. Sin altura no se puede usar setpos (caerías dentro del suelo): ese sitio sale sin comando.

Nada de esto toca CS2: son líneas para copiar y pegar en su consola.
"""
import math
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import db

CELL = 32            # casilla del mapa de alturas (unidades del juego)
Z_STEP = 8
Z_MERGE = 40         # alturas a menos de esto en la misma casilla son el mismo suelo
SAFE_Z = 8           # un poco por encima del suelo: mejor caer que quedarse dentro
_lock = threading.Lock()
_state = {"running": False, "done": 0, "total": 0}


def _ensure():
    db.ex("""CREATE TABLE IF NOT EXISTS map_heights (map TEXT, cx INTEGER, cy INTEGER, z INTEGER, n INTEGER,
             PRIMARY KEY (map, cx, cy, z))""")
    db.ex("CREATE TABLE IF NOT EXISTS map_heights_done (src TEXT PRIMARY KEY, at TEXT)")


# ------------------------------------------------------------------ mapa de alturas
def _add_points(map_name, pts, src):
    """pts: [(x, y, z)] en coordenadas del juego."""
    cnt = Counter()
    for x, y, z in pts:
        try:
            if x is None or y is None or z is None or any(math.isnan(float(v)) for v in (x, y, z)):
                continue
        except (TypeError, ValueError):
            continue
        cnt[(round(x / CELL), round(y / CELL), int(round(z / Z_STEP) * Z_STEP))] += 1
    now = datetime.now().isoformat(timespec="seconds")
    with db.transaction() as c:
        for (cx, cy, z), n in cnt.items():
            c.execute("""INSERT INTO map_heights (map, cx, cy, z, n) VALUES (?,?,?,?,?)
                         ON CONFLICT(map, cx, cy, z) DO UPDATE SET n = n + excluded.n""", (map_name, cx, cy, z, n))
        c.execute("INSERT OR REPLACE INTO map_heights_done (src, at) VALUES (?, ?)", (src, now))


def _done(src):
    return bool(db.q1("SELECT 1 FROM map_heights_done WHERE src=?", (src,)))


def from_demo(path, map_name, events=None):
    """Alturas de una demo: dónde disparan y mueren los jugadores (todos están de pie en el suelo)."""
    _ensure()
    src = "demo:" + Path(path).name.lower()
    if _done(src):
        return 0
    if events is None:
        from . import demoevents
        events = demoevents.cached(path)          # al importar: lo que ya se leyó para el resto de análisis
    if events is None:
        from .demoparse import DemoParser
        events = {}
        for name, df in DemoParser(str(path)).parse_events(["player_death", "weapon_fire"], player=["X", "Y", "Z"]):
            events[name] = df.to_dict("records") if df is not None and len(df) else []
    pts = []
    for r in events.get("weapon_fire") or []:
        pts.append((r.get("user_X"), r.get("user_Y"), r.get("user_Z")))
    for r in events.get("player_death") or []:
        pts.append((r.get("user_X"), r.get("user_Y"), r.get("user_Z")))
        pts.append((r.get("attacker_X"), r.get("attacker_Y"), r.get("attacker_Z")))
    _add_points(map_name, pts, src)
    return len(pts)


def _from_other_sources():
    """Tus posiciones en vivo (GSI) y las de los lineups: una vez cada partida o cada lote."""
    for m in db.q("""SELECT DISTINCT g.match_id, m.map FROM gsi_events g JOIN matches m ON m.id = g.match_id
                     WHERE g.z IS NOT NULL"""):
        src = f"gsi:{m['match_id']}"
        if m["map"] and not _done(src):
            pts = [(r["x"], r["y"], r["z"]) for r in db.q("SELECT x, y, z FROM gsi_events WHERE match_id=? AND z IS NOT NULL",
                                                         (m["match_id"],))]
            _add_points(m["map"], pts, src)
    try:      # desde dónde se tiran las granadas (sin las de salto: en el aire no es el suelo)
        n = db.q1("SELECT COUNT(*) n FROM nade_throws WHERE jump=0")["n"]
    except Exception:
        return
    src = f"lineups:{n}"
    if n and not _done(src):
        by_map = defaultdict(list)
        for r in db.q("SELECT map, sx, sy, sz FROM nade_throws WHERE jump=0"):
            by_map[r["map"]].append((r["sx"], r["sy"], r["sz"]))
        db.ex("DELETE FROM map_heights_done WHERE src LIKE 'lineups:%'")
        for mp, pts in by_map.items():
            _add_points(mp, pts, src)


def height(map_name, x, y, near_z=None, lower_z=None, lower=None):
    """Altura del suelo en (x, y): la más repetida en esa casilla (o la más cercana a near_z). Si se sabe
    el piso (mapas de dos pisos), solo cuentan las alturas de ese piso. None si no hay datos cerca."""
    cx, cy = round(x / CELL), round(y / CELL)
    for r in (0, 1, 2):
        rows = db.q("""SELECT cx, cy, z, n FROM map_heights WHERE map=? AND cx BETWEEN ? AND ? AND cy BETWEEN ? AND ?""",
                    (map_name, cx - r, cx + r, cy - r, cy + r))
        if lower is not None and lower_z is not None:
            rows = [q for q in rows if (q["z"] < lower_z) == bool(lower)]
        if not rows:
            continue
        floors = []                                     # [z, n, distancia mínima]
        for q in sorted(rows, key=lambda q: q["z"]):
            d = math.hypot(q["cx"] - cx, q["cy"] - cy)
            if floors and q["z"] - floors[-1][3] <= Z_MERGE:
                f = floors[-1]
                f[1] += q["n"] / (1 + d)
                f[3] = q["z"]
                if q["n"] > f[4]:
                    f[0], f[4] = q["z"], q["n"]
            else:
                floors.append([q["z"], q["n"] / (1 + d), d, q["z"], q["n"]])
        if near_z is not None:
            best = min(floors, key=lambda f: abs(f[0] - near_z))
        else:
            best = max(floors, key=lambda f: f[1])
        return best[0]
    return None


def backfill():
    """Mapa de alturas con las demos que siguen en el disco (una lectura ligera por demo, una sola vez)."""
    _ensure()
    with _lock:
        if _state["running"]:
            return
        _state.update(running=True, done=0)
    try:
        _from_other_sources()
        rows = [r for r in db.q_all("SELECT id, demo_file, map FROM matches WHERE demo_file IS NOT NULL AND map IS NOT NULL")
                if Path(r["demo_file"]).exists() and not _done("demo:" + Path(r["demo_file"]).name.lower())]
        _state["total"] = len(rows)
        for r in rows:
            try:
                from_demo(r["demo_file"], r["map"])
            except Exception as e:
                print("[practica]", Path(r["demo_file"]).name, str(e)[:120])
                _add_points(r["map"], [], "demo:" + Path(r["demo_file"]).name.lower())
            _state["done"] += 1
            time.sleep(0.3)
    finally:
        _state["running"] = False


def backfill_async(delay=0):
    def run():
        if delay:
            time.sleep(delay)
        try:
            backfill()
        except Exception as e:
            print("[practica]", e)
    threading.Thread(target=run, name="practica", daemon=True).start()


def pending():
    _ensure()
    return sum(1 for r in db.q_all("SELECT demo_file FROM matches WHERE demo_file IS NOT NULL")
               if Path(r["demo_file"]).exists() and not _done("demo:" + Path(r["demo_file"]).name.lower()))


# ------------------------------------------------------------------ tus muertes por sitio
def _world(ov, px, py):
    return px * ov["scale"] + ov["pos_x"], ov["pos_y"] - py * ov["scale"]


def _angles(v, a):
    """De tu sitio (v) mirando al del rival (a), a la altura de los ojos de los dos (de pie)."""
    dx, dy, dz = a[0] - v[0], a[1] - v[1], a[2] - v[2]
    yaw = math.degrees(math.atan2(dy, dx))
    pitch = -math.degrees(math.atan2(dz, math.hypot(dx, dy)))
    return round(pitch, 1), round(yaw, 1)


def _fmt(v):
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


SETUP = ("sv_cheats 1; mp_limitteams 0; mp_autoteambalance 0; mp_warmup_end; mp_freezetime 0; mp_roundtime 60; "
         "mp_roundtime_defuse 60; mp_buy_anywhere 1; mp_buytime 99999; mp_maxmoney 60000; mp_startmoney 60000; "
         "mp_respawn_on_death_t 1; mp_respawn_on_death_ct 1; sv_infinite_ammo 1; bot_kick; bot_quota_mode normal; "
         "bot_difficulty 3; bot_stop 1; mp_restartgame 1")


def setup_line(side, shoot=False):
    """Línea de preparación para practicar las muertes de un lado: tú en ese lado y un bot rival."""
    you, bot = ("2", "ct") if side == "T" else ("3", "t")
    line = SETUP.replace("bot_stop 1", "bot_stop 0; bot_freeze 1; bot_dont_shoot 0" if shoot else "bot_stop 1")
    return f"{line}; jointeam {you}; bot_add_{bot}"


def deaths(map_name, steamids, last=None, mode=None):
    """Tus muertes en ese mapa juntadas por (tu zona, zona del rival), de más a menos repetidas."""
    from . import callouts, radar
    from .extras import _demo_matches
    _ensure()
    ov = radar.overview(map_name)
    if not ov:
        return {"map": map_name, "spots": [], "matches": 0, "deaths": 0}
    lower_z = ov.get("lower_max_z")
    where, args = "m.status='finished' AND m.map=?", [map_name]
    if mode:
        where += " AND m.mode=?"
        args.append(mode)
    ms = _demo_matches(where, args)
    if last:
        ms = ms[-int(last):]
    mine = set(steamids)
    groups = defaultdict(list)
    total = 0
    for m in ms:
        me = m["my_steamid"]
        if me not in mine and mine:
            continue
        for k in m["data"].get("kills", []):
            if k.get("v") != me or k.get("tk") or not k.get("a") or k.get("a") == me or k.get("ax") is None or k.get("vx") is None:
                continue
            total += 1
            vx, vy = _world(ov, k["vx"], k["vy"])
            ax, ay = _world(ov, k["ax"], k["ay"])
            vz, az = k.get("vz"), k.get("az")
            if vz is None:
                vz = height(map_name, vx, vy, lower_z=lower_z, lower=k.get("vl") == "lower")
            if az is None:
                az = height(map_name, ax, ay, lower_z=lower_z, lower=k.get("al") == "lower")
            zv = callouts.zone_at(map_name, k["vx"], k["vy"], k.get("vl", ""), vz)
            za = callouts.zone_at(map_name, k["ax"], k["ay"], k.get("al", ""), az)
            groups[(zv, za)].append({"m": m["id"], "at": m["played_at"], "r": k.get("r"), "t": k.get("t"), "side": k.get("vs"),
                                     "w": k.get("w") or "", "hs": bool(k.get("hs")),
                                     "v": (vx, vy, vz), "a": (ax, ay, az),
                                     "pv": (k["vx"], k["vy"], k.get("vl", "")), "pa": (k["ax"], k["ay"], k.get("al", ""))})
    spots = []
    for (zv, za), g in groups.items():
        # El caso más típico del grupo: el que está más cerca de todos los demás (tu sitio y el del rival)
        def cost(c):
            return sum(math.hypot(c["v"][0] - o["v"][0], c["v"][1] - o["v"][1]) +
                       math.hypot(c["a"][0] - o["a"][0], c["a"][1] - o["a"][1]) for o in g)
        rep = min(g, key=cost) if len(g) > 2 else g[-1]
        # Si el representante no tiene altura, el más cercano que sí la tenga
        if rep["v"][2] is None or rep["a"][2] is None:
            ok = [c for c in g if c["v"][2] is not None and c["a"][2] is not None]
            if ok:
                rep = min(ok, key=cost)
        v, a = rep["v"], rep["a"]
        sides = Counter(c["side"] for c in g if c["side"])
        side = sides.most_common(1)[0][0] if sides else ""
        weapons = Counter(c["w"] for c in g if c["w"])
        dist = math.hypot(a[0] - v[0], a[1] - v[1])
        spot = {
            "you": zv or "", "them": za or "", "n": len(g), "side": side, "sides": dict(sides),
            "hs": sum(c["hs"] for c in g), "weapons": weapons.most_common(3), "dist": round(dist),
            "last": max(c["at"] or "" for c in g),
            "pv": rep["pv"], "pa": rep["pa"],
            "others": [[c["pv"][0], c["pv"][1], c["pv"][2], c["pa"][0], c["pa"][1], c["pa"][2]] for c in g if c is not rep][:40],
            "match": rep["m"], "round": rep["r"], "tick": rep["t"],
        }
        if v[2] is not None and a[2] is not None:
            pitch, yaw = _angles((v[0], v[1], v[2] + 64), (a[0], a[1], a[2] + 64))
            vs = f"setpos {_fmt(v[0])} {_fmt(v[1])} {_fmt(v[2] + SAFE_Z)}; setang {_fmt(pitch)} {_fmt(yaw)} 0"
            go_bot = f"setpos {_fmt(a[0])} {_fmt(a[1])} {_fmt(a[2] + SAFE_Z)}; setang 89 {_fmt(yaw)} 0"
            spot.update(pos=[round(v[0], 1), round(v[1], 1), round(v[2])], enemy=[round(a[0], 1), round(a[1], 1), round(a[2])],
                        go=vs, bot=go_bot, line=f"{go_bot}; bot_place; {vs}")
        spots.append(spot)
    spots.sort(key=lambda s: (s["n"], s["last"]), reverse=True)
    return {"map": map_name, "matches": len(ms), "deaths": total, "spots": spots,
            "setup": {"T": setup_line("T"), "CT": setup_line("CT")},
            "setup_shoot": {"T": setup_line("T", True), "CT": setup_line("CT", True)},
            "heights": {"pending": pending(), "running": _state["running"], "done": _state["done"], "total": _state["total"]}}
