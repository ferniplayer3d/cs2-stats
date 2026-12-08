"""Niveles y prestigios: cada partida da XP según lo que hiciste por tu equipo.

Nivel 1 a 55. Al pasar del 55 subes de prestigio y vuelves al nivel 10. Cada nivel cuesta un poco más
que el anterior: los primeros salen en 1–2 partidas y los últimos en unas 6–7 (en CS2 cuesta bastante más).
Las partidas sin demo (csstats) no traen MVPs, KAST ni utilidad, así que dan menos XP: solo cuenta lo que se sabe.
"""
import threading

from . import db

MAX_LEVEL = 55
PRESTIGE_LEVEL = 10          # al subir de prestigio vuelves a este nivel
BASE_COST, STEP_COST = 1000, 60

# XP de cada cosa (clave, texto, XP por unidad)
RATES = [
    ("played", "Partida terminada", 100),
    ("win", "Victoria", 150),
    ("tie", "Empate", 50),
    ("round", "Ronda ganada", 8),
    ("kill", "Baja", 12),
    ("hs", "Baja a la cabeza (extra)", 3),
    ("assist", "Asistencia", 5),
    ("mvp", "MVP de la ronda", 15),
    ("open", "Duelo inicial ganado", 10),
    ("kast", "Ronda en la que aportas (KAST)", 3),
    ("flash", "Enemigo cegado", 3),
    ("util", "Cada 10 de daño con granadas", 1),
    ("k3", "Ronda de 3 bajas", 15),
    ("k4", "Ronda de 4 bajas", 30),
    ("k5", "ACE", 60),
    ("clutch", "Clutch ganado (por cada rival)", 20),
]
RATE = {k: v for k, _, v in RATES}


def level_cost(level):
    """XP para pasar de este nivel al siguiente."""
    return BASE_COST + STEP_COST * (level - 1)


def place(total):
    """Prestigio, nivel y XP dentro del nivel para un total de XP."""
    prestige, level, xp = 0, 1, int(total)
    while True:
        c = level_cost(level)
        if xp < c:
            break
        xp -= c
        level += 1
        if level > MAX_LEVEL:
            prestige += 1
            level = PRESTIGE_LEVEL
    return {"prestige": prestige, "level": level, "xp": xp, "need": level_cost(level)}


def match_xp(m, clutch_vs=()):
    """XP de una partida, por partes."""
    parts = {
        "played": 1,
        "win": 1 if m["result"] == "W" else 0,
        "tie": 1 if m["result"] == "T" else 0,
        "round": m["my_score"] or 0,
        "kill": m["kills"] or 0,
        "hs": m["hs_kills"] or 0,
        "assist": m["assists"] or 0,
        "mvp": m["mvps"] or 0,
        "open": m["opening_kills"] or 0,
        "kast": m["kast_rounds"] or 0,
        "flash": m["enemies_flashed"] or 0,
        "util": (m["utility_damage"] or 0) // 10,
        "k3": m["k3"] or 0,
        "k4": m["k4"] or 0,
        "k5": m["k5"] or 0,
        "clutch": sum(clutch_vs),
    }
    xp = {k: n * RATE[k] for k, n in parts.items() if n}
    return sum(xp.values()), xp


_cache = {}
_lock = threading.Lock()


def compute():
    sig = (db.active_account(),) + tuple(db.q1("SELECT count(*) n, max(id) i, sum(kills) k, sum(my_score) s FROM matches WHERE status='finished'").values())
    with _lock:
        if _cache.get("sig") == sig:
            return _cache["res"]
    ms = db.q("""SELECT id, map, played_at, result, my_score, enemy_score, kills, hs_kills, assists, mvps, opening_kills,
                        kast_rounds, enemies_flashed, utility_damage, k3, k4, k5
                 FROM matches WHERE status='finished' AND COALESCE(mode,'') NOT IN ('custom') ORDER BY played_at""")
    clutches = {}
    try:
        from . import extras
        for c in extras.duels("status='finished'", [], full=True)["clutch_list"]:
            if c["won"]:
                clutches.setdefault(c["match_id"], []).append(c["vs"])
    except Exception as e:
        print("[xp] clutches:", e)
    total, recent, by_src = 0, [], {}
    for m in ms:
        before = place(total)
        gain, parts = match_xp(m, clutches.get(m["id"], ()))
        total += gain
        after = place(total)
        for k, v in parts.items():
            by_src[k] = by_src.get(k, 0) + v
        recent.append({"match_id": m["id"], "map": m["map"], "date": m["played_at"], "result": m["result"],
                       "score": f"{m['my_score'] or 0}–{m['enemy_score'] or 0}", "xp": gain, "parts": parts,
                       "level_up": (after["prestige"], after["level"]) != (before["prestige"], before["level"]),
                       "prestige_up": after["prestige"] > before["prestige"],
                       "after": {"prestige": after["prestige"], "level": after["level"]}})
    res = {**place(total), "total": total, "matches": len(ms), "max_level": MAX_LEVEL, "prestige_level": PRESTIGE_LEVEL,
           "rates": [{"key": k, "label": lb, "xp": v} for k, lb, v in RATES],
           "sources": sorted(({"key": k, "xp": v} for k, v in by_src.items()), key=lambda x: -x["xp"]),
           "recent": list(reversed(recent))[:12],
           "avg": round(total / len(ms)) if ms else 0}
    with _lock:
        _cache.update(sig=sig, res=res)
    return res


def brief():
    """Lo justo para la barra del menú (va en /api/status)."""
    r = compute()
    return {k: r[k] for k in ("prestige", "level", "xp", "need", "total")}
