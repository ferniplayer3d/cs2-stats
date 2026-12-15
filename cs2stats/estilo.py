"""Estilo de juego y comparación con profesionales (Análisis → Estilo de juego).

Cada jugador se resume en 14 rasgos medidos igual para todos a partir de los datos espaciales de la demo
(heat.analyze): cuánto busca el primer duelo y cuánto lo gana, AWP, intercambios, flashes y rivales cegados,
granadas, cuánto juega lejos de su equipo, clutch, bajas por ronda, supervivencia, cabeza, primera bala y
reacción. Tus rasgos salen de tus demos; los de los profesionales, de las demos de demos\\pro (las mismas de
Lineups: al procesar una demo pro se guardan también los rasgos de sus 10 jugadores, tabla style_rows).

Cada rasgo se pone en percentil frente a los profesionales (50 = como el profesional medio). El parecido es
la distancia entre los rasgos en unidades de desviación típica de los profesionales (z), con más peso en
los rasgos que definen un estilo (primer duelo, AWP, apoyo, lurk) que en los de nivel (puntería, reacción).
"""
import json
import math
import statistics
import threading
from collections import defaultdict

from . import db

VERSION = 1
TICKRATE = 64
TRADE_TICKS = 5 * TICKRATE
MIN_ROUNDS = 40              # un profesional entra en la comparación con 40 rondas o más (2 mapas)
# id, nombre, qué mide, peso en el parecido, ¿más es mejor? (None: es estilo, no nivel)
ATTRS = [
    ("entry", "Primer duelo", "rondas en las que eres el primero en matar o morir", 1.6, None),
    ("open_win", "Gana el primer duelo", "de tus primeros duelos, los que ganas", 0.8, True),
    ("awp", "AWP", "bajas con AWP o Scout", 1.6, None),
    ("trade", "Intercambios", "bajas que vengan a un compañero (5 s)", 1.0, None),
    ("flash", "Flashes", "flashes por ronda", 1.3, None),
    ("blind", "Ciega rivales", "rivales cegados por ronda", 1.0, True),
    ("util", "Granadas", "granadas por ronda (todas)", 1.0, None),
    ("iso", "Juega solo", "distancia media al compañero más cercano (lurk)", 1.4, None),
    ("clutch", "Clutch", "rondas en las que te quedas solo contra uno o más", 0.8, None),
    ("kpr", "Bajas por ronda", "bajas por ronda", 0.8, True),
    ("surv", "Supervivencia", "rondas en las que sigues vivo al final", 0.8, True),
    ("hs", "A la cabeza", "bajas a la cabeza", 0.6, True),
    ("first", "Primera bala", "acierto de la primera bala con un rival a la vista", 0.6, True),
    ("react", "Reacción", "rapidez en hacer daño desde que ves al rival", 0.6, True),
]
_lock = threading.Lock()
_tables = []
_mine_cache = {}
status = {"running": False, "current": "", "done": 0, "total": 0, "error": None}


def _ensure():
    if _tables:
        return
    db.ex("""CREATE TABLE IF NOT EXISTS style_rows (
                src TEXT, mkey TEXT, steamid TEXT, name TEXT, team TEXT, map TEXT, version INTEGER, data TEXT,
                at TEXT DEFAULT (datetime('now','localtime')), PRIMARY KEY (src, mkey, steamid))""")
    _tables.append(1)


# ---------------------------------------------------------------- contadores de una demo
def counters(d):
    """Por jugador: sumas de una partida (sus datos espaciales). Igual para tus demos y las de los pros."""
    scale = float(d.get("scale") or 5.0)
    kills = sorted(d.get("kills", []), key=lambda k: k["t"])
    by_r = defaultdict(list)
    for k in kills:
        if not k.get("tk"):
            by_r[k["r"]].append(k)
    roster = defaultdict(lambda: defaultdict(set))
    for p in d.get("positions", []):
        if p.get("s"):
            roster[p["r"]][p["s"]].add(p["p"])
    for k in kills:
        if k.get("a") and k.get("as_"):
            roster[k["r"]][k["as_"]].add(k["a"])
        if k.get("v") and k.get("vs"):
            roster[k["r"]][k["vs"]].add(k["v"])
    c = defaultdict(lambda: defaultdict(float))
    for rn, sides in roster.items():
        ks = by_r.get(rn, [])
        dead = {k["v"] for k in ks}
        for s, ps in sides.items():
            for p in ps:
                c[p]["rounds"] += 1
                if p not in dead:
                    c[p]["surv"] += 1
        if ks:
            f = ks[0]
            if f.get("a"):
                c[f["a"]]["open_k"] += 1
            c[f["v"]]["open_d"] += 1
        for i, k in enumerate(ks):
            a, v = k.get("a"), k.get("v")
            c[v]["deaths"] += 1
            if not a or a == v:
                continue
            c[a]["kills"] += 1
            if k.get("hs"):
                c[a]["hs"] += 1
            if (k.get("w") or "") in ("awp", "ssg08"):
                c[a]["awp"] += 1
            team = sides.get(k.get("as_")) or set()
            if any(x.get("a") == v and x.get("v") in team and x.get("v") != a and 0 <= k["t"] - x["t"] <= TRADE_TICKS for x in ks[:i]):
                c[a]["trade"] += 1
        # clutch: el último vivo de su lado contra uno o más
        alive = {s: set(ps) for s, ps in sides.items()}
        done = set()
        for k in ks:
            for s in alive.values():
                s.discard(k.get("v"))
            for s, ps in alive.items():
                o = "CT" if s == "T" else "T"
                if len(ps) == 1 and alive.get(o) and len(sides.get(s, ())) > 1 and s not in done:
                    done.add(s)
                    c[next(iter(ps))]["clutch"] += 1
    # Las demos de HLTV no traen quién queda cegado (player_blind): ahí «Ciega rivales» no cuenta
    has_blind = any(u.get("en") for u in d.get("utility", []) if u["k"] == "flash")
    for u in d.get("utility", []):
        p = u.get("p")
        if not p:
            continue
        c[p]["util"] += 1
        if u["k"] == "flash":
            c[p]["flash"] += 1
            if has_blind:
                c[p]["blind"] += u.get("en") or 0
    # distancia al compañero vivo más cercano (muestras cada 2 s; en unidades del juego)
    last_r, bucket, seen = None, [], set()

    def flush(b):
        for s in ("T", "CT"):
            team = [p for p in b if p.get("s") == s]
            if len(team) < 2:
                continue
            for p in team:
                dmin = min(math.hypot(p["x"] - q["x"], p["y"] - q["y"]) for q in team if q is not p)
                c[p["p"]]["iso"] += dmin * scale
                c[p["p"]]["iso_n"] += 1
    for p in d.get("positions", []):
        if p["r"] != last_r or p["p"] in seen:
            flush(bucket)
            bucket, seen, last_r = [], set(), p["r"]
        bucket.append(p)
        seen.add(p["p"])
    flush(bucket)
    for sid, a in (d.get("aim") or {}).items():
        n = (a.get("n") or {}) if isinstance(a.get("n"), dict) else {}
        if a.get("first_acc") is not None:
            w = n.get("first_acc") or a.get("shots") or 1
            c[sid]["first"] += a["first_acc"] * w
            c[sid]["first_n"] += w
        if a.get("ttd") is not None:
            w = n.get("ttd") or 1
            c[sid]["react"] += a["ttd"] * w
            c[sid]["react_n"] += w
    if has_blind:
        for v in c.values():
            v["blind_r"] = v.get("rounds", 0)
    return {sid: dict(v) for sid, v in c.items() if v.get("rounds")}


def add(a, b):
    for k, v in b.items():
        a[k] = a.get(k, 0) + v
    return a


def attrs(s):
    """Rasgos de un jugador a partir de sus sumas."""
    r = s.get("rounds") or 0
    if not r:
        return {}
    k, ok, od = s.get("kills", 0), s.get("open_k", 0), s.get("open_d", 0)
    out = {"entry": 100 * (ok + od) / r, "open_win": 100 * ok / (ok + od) if ok + od >= 5 else None,
           "awp": 100 * s.get("awp", 0) / k if k >= 5 else None, "trade": 100 * s.get("trade", 0) / k if k >= 5 else None,
           "flash": s.get("flash", 0) / r, "blind": s.get("blind", 0) / s["blind_r"] if s.get("blind_r") else None,
           "util": s.get("util", 0) / r,
           "iso": s["iso"] / s["iso_n"] if s.get("iso_n") else None, "clutch": 100 * s.get("clutch", 0) / r,
           "kpr": k / r, "surv": 100 * s.get("surv", 0) / r, "hs": 100 * s.get("hs", 0) / k if k >= 5 else None,
           "first": s["first"] / s["first_n"] if s.get("first_n") else None,
           "react": s["react"] / s["react_n"] if s.get("react_n") else None}
    return out


# ---------------------------------------------------------------- demos de profesionales
def _teams(dem_path):
    """Nombre del equipo de cada jugador (clan del marcador) en una demo pro."""
    from .demoparse import DemoParser
    try:
        p = DemoParser(str(dem_path))
        out = {}
        for tick in (64 * 300, 64 * 900, 64 * 1500):   # a los 5, 15 y 25 minutos (por si alguno no está)
            for r in p.parse_ticks(["team_clan_name"], ticks=[tick]).to_dict():
                if r.get("team_clan_name") and str(r.get("steamid")) not in out:
                    out[str(r.get("steamid"))] = r["team_clan_name"]
        return out
    except Exception:
        return {}


def has(mkey):
    _ensure()
    return bool(db.q_all("SELECT 1 FROM style_rows WHERE src='pro' AND mkey=? LIMIT 1", (mkey,)))


def save_pro(mkey, data, map_name, dem_path=None):
    """Guarda los rasgos de los 10 jugadores de una demo pro ya analizada (heat.analyze)."""
    _ensure()
    cs = counters(data)
    teams = _teams(dem_path) if dem_path else {}
    names = data.get("players") or {}
    db.ex("DELETE FROM style_rows WHERE src='pro' AND mkey=?", (mkey,))
    for sid, c in cs.items():
        if c.get("rounds", 0) < 8:
            continue
        db.ex("""INSERT OR REPLACE INTO style_rows (src, mkey, steamid, name, team, map, version, data)
                 VALUES ('pro', ?, ?, ?, ?, ?, ?, ?)""",
              (mkey, sid, names.get(sid) or sid, teams.get(sid) or "", map_name, VERSION, json.dumps(c)))
    _pros_cache.clear()
    return len(cs)


def process_pro_file(f):
    """Una demo pro (.dem o el .rar/.zip de HLTV): analiza cada mapa y guarda sus rasgos. Solo lee archivos."""
    import re
    import shutil
    import subprocess
    from pathlib import Path
    from . import heat, lineups
    from .demoparse import DemoParser
    f = Path(f)
    if f.suffix.lower() == ".dem":
        dems, tmp = [f], None
    else:
        tmp = lineups.TMP_DIR / ("estilo_" + re.sub(r"[^\w.-]", "_", f.stem))
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        r = subprocess.run([lineups._tar(), "-xf", str(f), "-C", str(tmp)], capture_output=True, text=True,
                           creationflags=0x08000000, timeout=1800)
        if r.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError("No se pudo descomprimir: " + (r.stderr or "").strip()[:200])
        dems = sorted(tmp.rglob("*.dem"))
    n = 0
    try:
        for d in dems:
            mp = DemoParser(str(d)).parse_header().get("map_name")
            status["current"] = f"{f.name} · {d.name}"
            data = heat.analyze(str(d), mp)
            save_pro(f"{f.name}|{d.name}", data, mp, d)
            n += 1
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return n


def import_pro_files(paths):
    """En segundo plano: rasgos de varias demos pro (por ejemplo, las que ya pasaron por Lineups)."""
    def run():
        status.update(running=True, done=0, total=len(paths), error=None)
        for p in paths:
            try:
                process_pro_file(p)
            except Exception as e:
                status["error"] = f"{p}: {e}"
                print("[estilo]", p, e)
            status["done"] += 1
        status.update(running=False, current="")
    threading.Thread(target=run, daemon=True, name="estilo-pro").start()


_pros_cache = {}


def pros():
    """Profesionales con sus sumas (todas sus demos juntas) y rasgos."""
    if "v" in _pros_cache:
        return _pros_cache["v"]
    _ensure()
    acc, meta = {}, {}
    for r in db.q_all("SELECT steamid, name, team, map, mkey, data FROM style_rows WHERE src='pro'"):
        acc[r["steamid"]] = add(acc.get(r["steamid"], {}), json.loads(r["data"]))
        m = meta.setdefault(r["steamid"], {"name": r["name"], "team": r["team"], "maps": set(), "demos": set()})
        m["maps"].add(r["map"])
        m["demos"].add(r["mkey"].split("|")[0])
        if r["team"]:
            m["team"] = r["team"]
    out = []
    for sid, s in acc.items():
        if s.get("rounds", 0) >= MIN_ROUNDS:
            out.append({"steamid": sid, "name": meta[sid]["name"], "team": meta[sid]["team"],
                        "maps": sorted(meta[sid]["maps"]), "rounds": int(s["rounds"]), "attrs": attrs(s)})
    _pros_cache["v"] = out
    return out


# ---------------------------------------------------------------- tú
def mine(where="1=1", args=(), steamid=None):
    """Tus sumas en las partidas con demo (y, para comparar, las de los demás jugadores de tus partidas)."""
    rows = db.with_spatial(db.q(f"""SELECT m.id, m.map, m.my_steamid, s.version AS sver FROM matches m
                                   JOIN match_spatial s ON s.match_id = m.id WHERE {where} ORDER BY m.played_at DESC""", args))
    me, others, maps, by_map = {}, defaultdict(dict), defaultdict(int), defaultdict(dict)
    for m in rows:
        key = (m["id"], m["sver"])
        cs = _mine_cache.get(key)
        if cs is None:
            cs = _mine_cache[key] = counters(m["data"])
        sid = steamid or m["my_steamid"]
        if sid in cs:
            add(me, cs[sid])
            add(by_map[m["map"]], cs[sid])
            maps[m["map"]] += 1
        for p, c in cs.items():
            if p != sid:
                add(others[p], c)
    return me, others, dict(maps), dict(by_map), len(rows)


# ---------------------------------------------------------------- comparación
def _stats(population):
    st = {}
    for a, *_ in ATTRS:
        vals = [p[a] for p in population if p.get(a) is not None]
        if len(vals) >= 5:
            st[a] = (statistics.mean(vals), statistics.pstdev(vals) or 1e-9, sorted(vals))
    return st


def _pctl(sorted_vals, v):
    import bisect
    if v is None or not sorted_vals:
        return None
    lo = bisect.bisect_left(sorted_vals, v)
    hi = bisect.bisect_right(sorted_vals, v)
    return round(100 * (lo + hi) / 2 / len(sorted_vals))


def similarity(a, b, st):
    num = den = 0.0
    for key, _, _, w, _ in ATTRS:
        if key not in st or a.get(key) is None or b.get(key) is None:
            continue
        mu, sd, _ = st[key]
        num += w * ((a[key] - b[key]) / sd) ** 2
        den += w
    if not den:
        return None
    d = math.sqrt(num / den)            # distancia media en desviaciones típicas
    return round(100 * math.exp(-d * d / 2.0), 1), d


ROLES = [   # (rol, condición sobre los percentiles frente a los pros, descripción)
    ("AWPer", lambda p: (p.get("awp") or 0) >= 75, "La AWP es tu arma: muchas de tus bajas son con ella."),
    ("Entry", lambda p: (p.get("entry") or 0) >= 65, "Abres las rondas: eres de los primeros en buscar el duelo."),
    ("Lurker", lambda p: (p.get("iso") or 0) >= 70, "Juegas lejos de tu equipo: flancos, información y sorpresa."),
    ("Soporte", lambda p: (p.get("flash") or 0) >= 65 and (p.get("util") or 0) >= 55, "Tiras muchas granadas para que entren tus compañeros."),
    ("Rifler de intercambio", lambda p: (p.get("trade") or 0) >= 60, "Vas detrás del que entra y vengas sus muertes."),
    ("Ancla", lambda p: (p.get("surv") or 0) >= 60 and (p.get("entry") or 100) <= 45, "Aguantas tu zona y sobrevives: el último en caer."),
]


def profile(where="1=1", args=()):
    _ensure()
    me_s, others, maps, by_map, n_matches = mine(where, args)
    pro = pros()
    pro_demos = len({r["mkey"].split("|")[0] for r in db.q_all("SELECT DISTINCT mkey FROM style_rows WHERE src='pro'")})
    out = {"matches": n_matches, "rounds": int(me_s.get("rounds", 0)), "pros": len(pro), "pro_demos": pro_demos,
           "status": dict(status), "attrs": [], "similar": [], "roles": [], "maps": []}
    if not me_s.get("rounds"):
        return out
    me = attrs(me_s)
    lobby = [attrs(s) for s in others.values() if s.get("rounds", 0) >= 20]
    st_lobby = _stats(lobby)
    st = _stats([p["attrs"] for p in pro]) if len(pro) >= 10 else {}
    for key, label, desc, w, better in ATTRS:
        v = me.get(key)
        item = {"key": key, "label": label, "desc": desc, "value": _r(v), "better": better,
                "lobby": _r(st_lobby[key][0]) if key in st_lobby else None,
                "lobby_pct": _pctl(st_lobby[key][2], v) if key in st_lobby else None}
        if key in st:
            item.update(pro=_r(st[key][0]), pct=_pctl(st[key][2], v))
        out["attrs"].append(item)
    pct = {a["key"]: a.get("pct") if a.get("pct") is not None else a.get("lobby_pct") for a in out["attrs"]}
    for a in out["attrs"]:   # la reacción se mide en ms: menos es mejor, el percentil se da la vuelta
        if a["key"] == "react":
            for k in ("pct", "lobby_pct"):
                if a.get(k) is not None:
                    a[k] = 100 - a[k]
            pct["react"] = a.get("pct") if a.get("pct") is not None else a.get("lobby_pct")
    out["roles"] = [{"role": r, "desc": d} for r, cond, d in ROLES if cond(pct)] or \
        [{"role": "Todoterreno", "desc": "Ningún rasgo destaca mucho: haces un poco de todo."}]
    if st:
        sims = []
        for p in pro:
            s = similarity(me, p["attrs"], st)
            if s:
                diffs = []
                for key, label, desc, w, better in ATTRS:
                    if key in st and me.get(key) is not None and p["attrs"].get(key) is not None:
                        diffs.append((abs(me[key] - p["attrs"][key]) / st[key][1] * w, key, label, me[key], p["attrs"][key]))
                diffs.sort(reverse=True)
                pp = {k: _pctl(st[k][2], p["attrs"].get(k)) for k in st}
                if pp.get("react") is not None:
                    pp["react"] = 100 - pp["react"]
                sims.append({"name": p["name"], "team": p["team"], "rounds": p["rounds"], "maps": p["maps"],
                             "score": s[0], "steamid": p["steamid"], "pct": pp,
                             "attrs": {k: _r(v) for k, v in p["attrs"].items()},
                             "diff": [{"key": k, "label": l, "me": _r(a), "pro": _r(b)} for _, k, l, a, b in diffs[:3]]})
        sims.sort(key=lambda x: -x["score"])
        out["similar"] = sims[:5]
        out["pro_list"] = sorted(({"name": p["name"], "team": p["team"]} for p in pro), key=lambda x: (x["team"], x["name"]))
    # por mapa: tu rol en cada uno (con 2 partidas o más)
    for mp, s in sorted(by_map.items(), key=lambda kv: -maps.get(kv[0], 0)):
        if maps.get(mp, 0) < 2:
            continue
        a = attrs(s)
        p = {k: (_pctl(st[k][2], a.get(k)) if k in st else _pctl(st_lobby[k][2], a.get(k)) if k in st_lobby else None) for k, *_ in ATTRS}
        role = next((r for r, cond, _ in ROLES if cond(p)), "Todoterreno")
        out["maps"].append({"map": mp, "matches": maps[mp], "role": role, "entry": _r(a.get("entry")), "awp": _r(a.get("awp")),
                            "flash": _r(a.get("flash")), "iso": _r(a.get("iso"))})
    return out


def _r(v, nd=2):
    if v is None:
        return None
    return round(v, nd if abs(v) < 10 else 1)
