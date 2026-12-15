"""Buscador de jugadas: cada ronda de cada demo, con lo que hizo cada jugador, para filtrarla por tipo
(ACE, 4K, clutch, duelo inicial…), detalle (todo a la cabeza, a través de humo o de pared, desde lejos,
cuchillo, defusa ninja, remontada…), arma, lado, economía y resultado, y abrirla en la Replay o grabarla.

Una «jugada» es lo que hizo un jugador en una ronda. Por defecto se buscan las tuyas; también las de tus
compañeros y las de los rivales (por ejemplo, todos los ACE del AWP rival en Mirage).

De dónde sale cada cosa:
- bajas, posiciones y a través de humo o de pared: los datos espaciales de la demo (match_spatial)
- lado, ganador y economía (media del equipo): la tabla rounds
- bomba (plantada, desactivada): la repetición 2D, si existe
El índice de cada partida se calcula una vez y se guarda (tabla play_index); se rehace solo si cambia el
análisis de la demo o aparece su repetición.
"""
import json
import math
import threading
from collections import defaultdict

from . import db

VERSION = 1
TICKRATE = 64
TRADE_TICKS = 5 * TICKRATE
FAST_TICKS = 6 * TICKRATE
LONG_UNITS = 2000            # «desde lejos»: más de ~50 m entre los dos jugadores
CATS = {
    "rifle": ("ak47", "m4a1", "m4a1_silencer", "galilar", "famas", "aug", "sg556"),
    "sniper": ("awp", "ssg08", "scar20", "g3sg1"),
    "smg": ("mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"),
    "pistol": ("glock", "usp_silencer", "hkp2000", "p250", "elite", "fiveseven", "tec9", "cz75a", "deagle", "revolver"),
    "heavy": ("nova", "xm1014", "mag7", "sawedoff", "m249", "negev"),
    "grenade": ("hegrenade", "inferno", "molotov", "incgrenade", "flashbang", "smokegrenade", "decoy"),
    "zeus": ("taser",),
}
CAT_NAME = {"rifle": "Rifles", "sniper": "Francotirador", "smg": "Subfusiles", "pistol": "Pistolas",
            "heavy": "Escopetas y ametralladoras", "knife": "Cuchillo", "zeus": "Zeus", "grenade": "Granadas"}
# Tipos (se elige uno) y detalles (se pueden combinar; tienen que cumplirse todos)
TIPOS = ("ace", "4k", "3k", "2k", "clutch", "clutch_lost", "opening", "opening_lost")
DETALLES = ("hs", "fast", "smoke", "wall", "long", "knife", "zeus", "postplant", "retake", "defuse", "ninja",
            "eco_win", "comeback", "pistol", "nota")
_lock = threading.Lock()
_tables = []
_mem = {}                    # match_id -> (versión, rp, sver, jugadas)
status = {"building": 0, "done": 0}


def _ensure():
    if _tables:
        return
    db.ex("""CREATE TABLE IF NOT EXISTS play_index (
                match_id INTEGER PRIMARY KEY, version INTEGER, sver INTEGER, rp INTEGER, data TEXT)""")
    _tables.append(1)


def cat_of(w):
    w = (w or "").lower()
    if w.startswith("knife") or w == "bayonet":
        return "knife"
    for c, ws in CATS.items():
        if w in ws:
            return c
    return "other"


# ---------------------------------------------------------------- índice de una partida
def _econ(avg, pistol):
    if pistol:
        return "pistol"
    if avg is None:
        return None
    return "eco" if avg < 1500 else "force" if avg < 3500 else "full"


def _build(mid):
    """Todas las jugadas de una partida (de todos los jugadores)."""
    from . import replay
    m = (db.q_all("""SELECT m.id, m.map, m.my_steamid, s.version AS sver FROM matches m
                      JOIN match_spatial s ON s.match_id = m.id WHERE m.id=?""", (mid,)) or [None])[0]
    if not m:
        return None, None, False
    d = db.with_spatial([dict(m)])
    if not d:
        return None, m["sver"], False   # sin demo (solo lo registrado en vivo): no hay jugadas
    d = d[0]["data"]
    me, scale = m["my_steamid"], float(d.get("scale") or 5.0)
    rinfo = {r["num"]: r for r in db.q_all("SELECT * FROM rounds WHERE match_id=?", (mid,))}
    bomb = {}
    rp = replay.available(mid)
    if rp:
        try:
            for r in replay.load(mid)["rounds"]:
                bomb[r["n"]] = r.get("bomb") or []
        except Exception:
            rp = False
    kills = sorted((k for k in d.get("kills", []) if not k.get("tk")), key=lambda k: k["t"])
    by_round = defaultdict(list)
    for k in kills:
        by_round[k["r"]].append(k)
    roster = defaultdict(lambda: defaultdict(set))
    for p in d.get("positions", []):
        if p.get("s"):
            roster[p["r"]][p["s"]].add(p["p"])
    for k in kills:
        if k.get("a") and k.get("as_"):
            roster[k["r"]][k["as_"]].add(k["a"])
        if k.get("v") and k.get("vs"):
            roster[k["r"]][k["vs"]].add(k["v"])
    out = []
    prev_side = None
    for rn in sorted(set(by_round) | set(rinfo)):
        ks, ri = by_round.get(rn, []), rinfo.get(rn) or {}
        ros = roster.get(rn) or {}
        my_side = ri.get("my_side") or next((s for s, ps in ros.items() if me in ps), None)
        winner = ri.get("winner_side")
        pistol = rn == 1 or (prev_side is not None and my_side and my_side != prev_side
                             and (ri.get("team_equip") or 9999) <= 1200)
        prev_side = my_side or prev_side
        econ = {}
        if my_side:
            en = "CT" if my_side == "T" else "T"
            econ = {my_side: _econ(ri.get("team_equip"), pistol), en: _econ(ri.get("enemy_equip"), pistol)}
        # Bomba
        bev = sorted(bomb.get(rn, []), key=lambda b: b["t"])
        plant = next((b for b in bev if b["k"] == "plant"), None)
        defuse = next((b for b in bev if b["k"] == "defuse"), None)
        # Vivos tras cada baja: clutch (1vX) y remontadas (ganar tras ir 2 o más por detrás)
        alive = {s: set(ps) for s, ps in ros.items()}
        clutch, worst = {}, {}
        for k in ks:
            for s in alive.values():
                s.discard(k.get("v"))
            for s, ps in alive.items():
                o = "CT" if s == "T" else "T"
                them = alive.get(o, set())
                if len(ps) == 1 and them and len(ros.get(s, ())) > 1 and s not in clutch:
                    clutch[s] = (next(iter(ps)), len(them), k["t"])
                diff = len(ps) - len(them)
                if diff < (worst.get(s) or (0, 0, 0))[0]:
                    worst[s] = (diff, len(ps), len(them))
        ninja = False
        if defuse:   # ¿quedaban terroristas vivos al desactivar?
            t_alive = set(ros.get("T", ()))
            for k in ks:
                if k["t"] <= defuse["t"]:
                    t_alive.discard(k.get("v"))
            ninja = bool(t_alive)
        first = ks[0] if ks else None
        players = set()
        for ps in ros.values():
            players |= ps
        for p in players:
            side = next((s for s, ps in ros.items() if p in ps), None)
            mine = [k for k in ks if k.get("a") == p]
            death = next((k for k in ks if k.get("v") == p), None)
            cl = clutch.get(side) if side else None
            cl = cl if cl and cl[0] == p else None
            opening = None
            if first and first.get("a") == p:
                opening = True
            elif first and first.get("v") == p:
                opening = False
            is_def = bool(defuse and defuse.get("p") == p)
            if not mine and not cl and opening is None and not is_def:
                continue
            won = bool(winner and side == winner)
            kinds = []
            n = len(mine)
            if n >= 5:
                kinds.append("ace")
            elif n == 4:
                kinds.append("4k")
            elif n == 3:
                kinds.append("3k")
            elif n == 2:
                kinds.append("2k")
            if cl:
                kinds.append("clutch" if won else "clutch_lost")
            if opening is True:
                kinds.append("opening")
            elif opening is False:
                kinds.append("opening_lost")
            hs = sum(1 for k in mine if k.get("hs"))
            if n >= 2 and hs == n:
                kinds.append("hs")
            if n >= 3 and mine[-1]["t"] - mine[0]["t"] <= FAST_TICKS:
                kinds.append("fast")
            if any(k.get("smk") for k in mine):
                kinds.append("smoke")
            if any(k.get("wb") for k in mine):
                kinds.append("wall")
            dists = [math.hypot(k["ax"] - k["vx"], k["ay"] - k["vy"]) * scale for k in mine
                     if k.get("ax") is not None and k.get("vx") is not None]
            if dists and max(dists) >= LONG_UNITS:
                kinds.append("long")
            cats = [cat_of(k.get("w")) for k in mine]
            if "knife" in cats:
                kinds.append("knife")
            if "zeus" in cats:
                kinds.append("zeus")
            if plant and any(k["t"] > plant["t"] for k in mine):
                kinds.append("postplant" if side == "T" else "retake" if won else "postplant")
            if is_def:
                kinds.append("defuse")
                if ninja:
                    kinds.append("ninja")
            o = ("CT" if side == "T" else "T") if side else None
            if won and econ.get(side) in ("eco", "force") and econ.get(o) == "full":
                kinds.append("eco_win")
            wv = worst.get(side) if side else None
            if won and wv and wv[0] <= -2:
                kinds.append("comeback")
            if pistol:
                kinds.append("pistol")
            # Puntuación (para ordenar «Mejores»): como Mejores momentos, con los detalles nuevos
            score = {5: 100, 4: 80, 3: 55, 2: 25, 1: 8}.get(min(n, 5), 0)
            if cl and won:
                score = max(score, 45 + 12 * cl[1]) + (10 if n >= 3 else 0)
            elif cl:
                score += 3 + 2 * cl[1]
            score += (10 if "fast" in kinds else 0) + (8 if "hs" in kinds else 0) + (6 if "smoke" in kinds else 0) \
                + (6 if "wall" in kinds else 0) + (15 if "knife" in kinds else 0) + (12 if "zeus" in kinds else 0) \
                + (4 if "long" in kinds else 0) + (10 if "eco_win" in kinds else 0) + (8 if "comeback" in kinds else 0) \
                + (5 if opening else 0) + (20 if "ninja" in kinds else 6 if is_def else 0)
            t0 = min([k["t"] for k in mine] + ([cl[2]] if cl else []) + ([death["t"]] if death and not mine else [])
                     + ([defuse["t"] - 10 * TICKRATE] if is_def else []) or [0])
            out.append({"r": rn, "p": p, "s": side, "ms": my_side, "won": won, "n": n, "hs": hs, "w": [k.get("w") for k in mine],
                        "k": kinds, "cl": cl[1] if cl else None, "e": econ.get(side), "eo": econ.get(o),
                        "cb": f"{wv[1]}v{wv[2]}" if "comeback" in kinds else None,
                        "dmg": ri.get("damage") if p == me else None, "sc": score,
                        "t": max(0, t0 - 4 * TICKRATE), "dt": death["t"] if death else None,
                        "fk": mine[0]["t"] if mine else None})
    return out, m["sver"], bool(rp)


def index(mid, sver=None):
    """Las jugadas de una partida, del índice guardado (o calculadas y guardadas)."""
    from . import replay
    _ensure()
    rp_now = replay.available(mid)
    hit = _mem.get(mid)
    if hit and hit[0] == VERSION and (sver is None or hit[2] == sver) and (hit[1] or not rp_now):
        return hit[3]
    row = db.q_all("SELECT version, sver, rp, data FROM play_index WHERE match_id=?", (mid,))
    if row:
        r = row[0]
        if r["version"] == VERSION and (sver is None or r["sver"] == sver) and (r["rp"] or not rp_now):
            plays = json.loads(r["data"])
            _mem[mid] = (VERSION, bool(r["rp"]), r["sver"], plays)
            return plays
    with _lock:
        plays, sv, rp = _build(mid)
    if plays is None:
        return []
    db.ex("INSERT OR REPLACE INTO play_index (match_id, version, sver, rp, data) VALUES (?, ?, ?, ?, ?)",
          (mid, VERSION, sv, 1 if rp else 0, json.dumps(plays, separators=(",", ":"))))
    _mem[mid] = (VERSION, rp, sv, plays)
    return plays


def warm():
    """Prepara el índice de todas las partidas con demo (en segundo plano al arrancar)."""
    rows = db.q_all("""SELECT m.id, s.version AS sver FROM matches m JOIN match_spatial s ON s.match_id = m.id
                       ORDER BY m.played_at DESC""")
    status["building"], status["done"] = len(rows), 0
    for r in rows:
        try:
            index(r["id"], r["sver"])
        except Exception as e:
            print("[jugadas]", r["id"], e)
        status["done"] += 1
    status["building"] = 0


def warm_async():
    threading.Thread(target=warm, daemon=True, name="jugadas").start()


# ---------------------------------------------------------------- búsqueda
LABEL = {"ace": "ACE", "4k": "4 bajas", "3k": "3 bajas", "2k": "2 bajas", "opening": "Primera baja",
         "opening_lost": "Primer muerto", "hs": "Todo a la cabeza", "fast": "Rápidas", "smoke": "A través de humo",
         "wall": "A través de pared", "long": "Desde lejos", "knife": "Cuchillo", "zeus": "Zeus",
         "postplant": "Con la bomba puesta", "retake": "Retake", "defuse": "Desactivó la bomba", "ninja": "Defusa ninja",
         "eco_win": "Ganada en eco", "comeback": "Remontada", "pistol": "Ronda de pistolas"}


def _tags(x):
    tags = []
    for k in x["k"]:
        if k == "clutch":
            tags.append(f"1v{x['cl']} ganado")
        elif k == "clutch_lost":
            tags.append(f"1v{x['cl']} perdido")
        elif k == "comeback" and x.get("cb"):
            tags.append(f"Remontada ({x['cb']})")
        elif k in LABEL:
            tags.append(LABEL[k])
    return tags


def _big(x):
    n = x["n"]
    if n >= 5:
        return "ACE"
    if n == 4:
        return "4K"
    if "clutch" in x["k"]:
        return f"1v{x['cl']}"
    if n == 3:
        return "3K"
    if "ninja" in x["k"]:
        return "NINJA"
    if n == 2:
        return "2K"
    if "clutch_lost" in x["k"]:
        return f"1v{x['cl']}"
    if "defuse" in x["k"] and not n:
        return "DEFUSE"
    return f"{n}K" if n else "1.º"


def search(where="1=1", args=(), f=None):
    """f: who (me|mate|enemy|all), tipo, det (lista), weapon (arma o cat:…), side, econ, res (won|lost), q (nombre),
    mid (una partida), sort (best|recent), limit, offset."""
    f = f or {}
    rows = db.q(f"""SELECT m.id, m.map, m.mode, m.played_at, m.result, m.my_score, m.enemy_score, m.my_steamid,
                           s.version AS sver FROM matches m JOIN match_spatial s ON s.match_id = m.id
                    WHERE {where} ORDER BY m.played_at DESC""", args)
    if f.get("mid"):
        rows = [r for r in rows if r["id"] == int(f["mid"])]
    if f.get("since"):   # montajes por periodo (Clips) y el del resumen del año
        rows = [r for r in rows if (r["played_at"] or "") >= f["since"]]
    if f.get("until"):
        rows = [r for r in rows if (r["played_at"] or "") < f["until"]]
    names = defaultdict(dict)
    if rows:
        for r in db.q_all(f"""SELECT match_id, steamid, name FROM match_players
                              WHERE match_id IN ({','.join(str(int(r['id'])) for r in rows)})"""):
            names[r["match_id"]][r["steamid"]] = r["name"]
    from . import notas
    marks = notas.by_round([r["id"] for r in rows])   # rondas con dibujos o notas tuyas en la Replay

    def kk(m, x):
        return x["k"] + ["nota"] if (m["id"], x["r"]) in marks else x["k"]
    who, tipo, det = f.get("who") or "me", f.get("tipo") or "", [x for x in (f.get("det") or []) if x in DETALLES]
    weapon, q = (f.get("weapon") or "").lower(), (f.get("q") or "").strip().lower()
    base, n_matches = [], 0
    for m in rows:
        plays = index(m["id"], m["sver"])
        if plays:
            n_matches += 1
        me = m["my_steamid"]
        for x in plays:
            if x["p"] == me:
                w = "me"
            elif x.get("ms") and x["s"]:
                w = "mate" if x["s"] == x["ms"] else "enemy"
            else:
                w = None
            if who != "all" and w != who:
                continue
            nm = names[m["id"]].get(x["p"]) or ""
            if q and q not in nm.lower():
                continue
            if f.get("side") and x["s"] != f["side"]:
                continue
            if f.get("econ") and x["e"] != f["econ"]:
                continue
            if f.get("res") == "won" and not x["won"] or f.get("res") == "lost" and x["won"]:
                continue
            if weapon:
                ok = [w_ for w_ in x["w"] if (cat_of(w_) == weapon[4:] if weapon.startswith("cat:") else (w_ or "").lower() == weapon)]
                if not ok:
                    continue
            base.append((m, x, w, nm))
    # Recuentos de cada tipo y detalle (con los demás filtros puestos), para los botones
    counts = defaultdict(int)
    weapons = defaultdict(int)
    for m, x, _, _ in base:
        for k in kk(m, x):
            counts[k] += 1
        if x["n"] >= 3:
            counts["3k+"] += 1
        if x["n"] >= 2:
            counts["2k+"] += 1
        for w_ in set(x["w"]):
            weapons[w_] += 1

    def tipo_ok(x):
        if not tipo:
            return True
        if tipo == "3k+":
            return x["n"] >= 3
        if tipo == "2k+":
            return x["n"] >= 2
        return tipo in x["k"]
    sel = [(m, x, w, nm) for m, x, w, nm in base if tipo_ok(x) and all(d in kk(m, x) for d in det)]
    if f.get("sort") == "recent":
        sel.sort(key=lambda t: (t[0]["played_at"] or "", -t[1]["r"]), reverse=True)
    else:   # estable: a igual puntuación, la más reciente primero (las partidas ya vienen así)
        sel.sort(key=lambda t: -t[1]["sc"])
    off, lim = int(f.get("offset") or 0), int(f.get("limit") or 40)
    lim = lim if f.get("nocap") else min(lim, 200)   # la exportación las quiere todas
    items = []
    for m, x, w, nm in sel[off:off + lim]:
        items.append({"match_id": m["id"], "map": m["map"], "mode": m["mode"], "played_at": m["played_at"],
                      "result": m["result"], "score_line": f"{m['my_score']}–{m['enemy_score']}",
                      "round": x["r"], "side": x["s"], "won": x["won"], "sid": x["p"], "name": nm, "who": w,
                      "me": w == "me", "kills": x["n"], "hs": x["hs"], "weapons": x["w"], "kinds": x["k"],
                      "tags": _tags(x), "big": _big(x), "score": x["sc"], "tick": x["t"], "econ": x["e"],
                      "econ_them": x["eo"], "damage": x["dmg"], "clutch": x["cl"],
                      "death_tick": x["dt"] if not x["n"] else None, "note": marks.get((m["id"], x["r"]))})
    return {"items": items, "total": len(sel), "matches": n_matches, "counts": dict(counts),
            "weapons": sorted(weapons.items(), key=lambda kv: -kv[1]),
            "building": status["building"] - status["done"] if status["building"] else 0}
