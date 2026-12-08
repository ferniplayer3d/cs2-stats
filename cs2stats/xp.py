"""Niveles y prestigios.

Niveles del 1 al 55, 1.457.200 XP en total para llegar al 55 y, al pasarlo, subes de prestigio
y vuelves al nivel 1. Cada nivel cuesta más que el anterior (de 4.000 XP el primero a unos 50.000 el último).

Los valores de cada acción están ajustados para que un prestigio (del nivel 1 al 55 y subir) salga en unas
60 partidas: una partida media da unas 25.000 XP (una baja = 700). Los primeros niveles salen en un tercio de
partida y los últimos en unas 2.
Las partidas sin demo (csstats) no traen MVPs, KAST ni utilidad, así que dan menos XP: solo cuenta lo que se sabe.

La XP de cada partida se apunta la primera vez que se cuenta (tabla xp_ledger) y ya no cambia: así el nivel
solo sube al jugar. Antes se recalculaba todo cada vez y subía solo al importar historial viejo (p. ej. partidas
de FACEIT de 2023), al completar partidas con datos nuevos (MVPs, duelos de FACEIT) o al recalcular retos
de semanas pasadas. Una partida nueva solo da XP si se jugó desde que empezó el registro (con unos días de
margen para demos que llegan tarde); el historial que se importe después se ve, pero con 0 XP.
"""
import json
import threading
from datetime import datetime, timedelta

from . import db

MAX_LEVEL = 55
PRESTIGE_LEVEL = 1           # al subir de prestigio vuelves a este nivel
TOTAL_TO_MAX = 1457200       # XP del nivel 1 al 55
FIRST_COST = 4000
_STEP = (TOTAL_TO_MAX - FIRST_COST * (MAX_LEVEL - 1)) // sum(range(MAX_LEVEL - 1))
COSTS = [FIRST_COST + _STEP * i for i in range(MAX_LEVEL - 1)]
COSTS[-1] += TOTAL_TO_MAX - sum(COSTS)   # el redondeo, al último nivel: suma exacta 1.457.200
PRESTIGE_COST = COSTS[-1]                # pasar del 55 al siguiente prestigio cuesta como el último nivel

# XP de cada cosa (clave, texto, XP por unidad)
RATES = [
    ("played", "Partida terminada", 3000),
    ("win", "Victoria", 7000),
    ("tie", "Empate", 3000),
    ("round", "Ronda ganada", 300),
    ("kill", "Baja", 700),
    ("hs", "Baja a la cabeza (extra)", 150),
    ("assist", "Asistencia", 350),
    ("mvp", "MVP de la ronda", 700),
    ("open", "Duelo inicial ganado", 500),
    ("kast", "Ronda en la que aportas (KAST)", 150),
    ("flash", "Enemigo cegado", 150),
    ("util", "Cada 10 de daño con granadas", 35),
    ("k3", "Ronda de 3 bajas", 800),
    ("k4", "Ronda de 4 bajas", 1700),
    ("k5", "ACE", 3500),
    ("clutch", "Clutch ganado (por cada rival)", 1000),
]
RATE = {k: v for k, _, v in RATES}


def level_cost(level):
    """XP para pasar de este nivel al siguiente (en el 55: para subir de prestigio)."""
    return COSTS[level - 1] if level < MAX_LEVEL else PRESTIGE_COST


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
_run = threading.Lock()   # un cálculo cada vez: la app pide /api/status y /api/xp a la vez y los dos escriben el registro
GRACE_DAYS = 3        # partidas jugadas hasta 3 días antes del registro (demos que se descargan tarde) sí cuentan

db.ex("""CREATE TABLE IF NOT EXISTS xp_ledger (match_id INTEGER PRIMARY KEY, xp INTEGER NOT NULL,
         parts TEXT, at TEXT)""")


def _since_key():
    return f"xp_desde:{db.active_account() or ''}"


def _since():
    """Desde cuándo cuenta el registro de esta cuenta (se fija la primera vez que hay partidas)."""
    v = db.get_setting(_since_key())
    return datetime.fromisoformat(v) if v else None


# Reinicio del progreso (Configuración → Niveles): no se borra nada, solo se cuenta desde la última partida
# registrada en ese momento. Se guarda por cuenta, con el reinicio anterior para poder deshacerlo.
def _reset_key():
    return f"xp_reinicio:{db.active_account() or ''}"


def reset_info():
    try:
        return json.loads(db.get_setting(_reset_key()) or "null")
    except ValueError:
        return None


def reset(undo=False):
    cur = reset_info()
    if undo:
        if not cur:
            return False
        prev = cur.get("prev")
        db.set_setting(_reset_key(), json.dumps(prev) if prev else "null")
        return True
    last = db.q1("SELECT COALESCE(max(id), 0) i FROM matches")["i"]
    if cur:
        cur.pop("prev", None)
    db.set_setting(_reset_key(), json.dumps({"after_id": last, "at": datetime.now().isoformat(timespec="seconds"), "prev": cur}))
    return True


def compute():
    with _run:
        return _compute()


def _compute():
    rs = reset_info() or {}
    after = int(rs.get("after_id") or 0)
    sig = (db.active_account(), after) + tuple(db.q1("SELECT count(*) n, max(id) i, sum(kills) k, sum(my_score) s, sum(assists) a, sum(mvps) v, "
                                                     "sum(kast_rounds) t, sum(opening_kills) o, sum(enemies_flashed) f, sum(utility_damage) u, "
                                                     "sum(k3 + k4 + k5) m, sum(hs_kills) h FROM matches WHERE status='finished'").values())
    with _lock:
        if _cache.get("sig") == sig:
            return _cache["res"]
    ms = db.q("""SELECT id, map, played_at, result, my_score, enemy_score, kills, deaths, hs_kills, assists, mvps, opening_kills,
                        kast_rounds, enemies_flashed, utility_damage, k3, k4, k5, damage, rounds, clutch_won
                 FROM matches WHERE status='finished' AND COALESCE(mode,'') NOT IN ('custom') AND id > ? ORDER BY played_at""", (after,))
    clutches = {}
    try:
        from . import extras
        for c in extras.duels("status='finished'", [], full=True)["clutch_list"]:
            if c["won"]:
                clutches.setdefault(c["match_id"], []).append(c["vs"])
    except Exception as e:
        print("[xp] clutches:", e)
    # Lo ya apuntado no se recalcula. La primera vez se apunta todo lo que hay (el nivel de siempre).
    led = {r["match_id"]: r for r in db.q_all("SELECT match_id, xp, parts FROM xp_ledger")}
    since = _since()
    if since is None and ms:
        since = datetime.now()
        db.set_setting(_since_key(), since.isoformat(timespec="seconds"))
        first = True
    else:
        first = False
    cut = (since - timedelta(days=GRACE_DAYS)) if since else None

    def played(m):
        try:
            return datetime.fromisoformat(str(m["played_at"]))
        except (TypeError, ValueError):
            return None

    def counts(m):
        if m["id"] in led:
            return led[m["id"]]["xp"] > 0
        if first:
            return True
        p = played(m)
        return p is not None and p >= cut

    # Mientras una partida es reciente su XP se puede completar (la demo llega después de los datos GSI
    # y trae MVPs, KAST, utilidad...). Pasados esos días queda fija.
    fresh = datetime.now() - timedelta(days=GRACE_DAYS)

    def frozen(m):
        if m["id"] not in led:
            return False
        p = played(m)
        return led[m["id"]]["xp"] == 0 or p is None or p < fresh
    # Retos semanales cumplidos (cs2stats/retos.py): su XP va a la partida en la que se cumplió cada uno.
    # Solo con partidas que dan XP, para que importar historial no complete retos de semanas pasadas.
    try:
        from . import retos
        bonus = retos.week_bonus([m for m in ms if counts(m)])
    except Exception as e:
        print("[xp] retos:", e)
        bonus = {}
    now = datetime.now().isoformat(timespec="seconds")
    total, recent, by_src, timeline = 0, [], {}, []
    for m in ms:
        before = place(total)
        if frozen(m):
            gain = led[m["id"]]["xp"]
            try:
                parts = json.loads(led[m["id"]]["parts"] or "{}")
            except ValueError:
                parts = {}
        else:
            if counts(m):
                gain, parts = match_xp(m, clutches.get(m["id"], ()))
                if bonus.get(m["id"]):
                    parts["retos"] = bonus[m["id"]]
                    gain += bonus[m["id"]]
            else:
                gain, parts = 0, {}
            if m["id"] not in led:
                db.ex("INSERT OR IGNORE INTO xp_ledger (match_id, xp, parts, at) VALUES (?, ?, ?, ?)",
                      (m["id"], gain, json.dumps(parts), now))
            elif led[m["id"]]["xp"] != gain:     # reciente: se completa con lo que traiga su demo
                db.ex("UPDATE xp_ledger SET xp=?, parts=?, at=? WHERE match_id=?", (gain, json.dumps(parts), now, m["id"]))
        total += gain
        after = place(total)
        for k, v in parts.items():
            by_src[k] = by_src.get(k, 0) + v
        recent.append({"match_id": m["id"], "map": m["map"], "date": m["played_at"], "result": m["result"],
                       "score": f"{m['my_score'] or 0}–{m['enemy_score'] or 0}", "xp": gain, "parts": parts,
                       "level_up": (after["prestige"], after["level"]) != (before["prestige"], before["level"]),
                       "prestige_up": after["prestige"] > before["prestige"],
                       "after": {"prestige": after["prestige"], "level": after["level"]}})
        timeline.append((m["played_at"], after["prestige"], after["level"], total))
    res = {**place(total), "total": total, "total_to_max": TOTAL_TO_MAX, "matches": len(ms), "max_level": MAX_LEVEL, "prestige_level": PRESTIGE_LEVEL,
           "rates": [{"key": k, "label": lb, "xp": v} for k, lb, v in RATES],
           "sources": sorted(({"key": k, "xp": v} for k, v in by_src.items()), key=lambda x: -x["xp"]),
           "recent": list(reversed(recent))[:12],
           "avg": round(total / len(ms)) if ms else 0,
           "reset_at": rs.get("at"), "can_undo": bool(rs)}
    with _lock:
        _cache.update(sig=sig, res=res, timeline=timeline)
    return res


def timeline():
    """[(fecha, prestigio, nivel, XP total)] después de cada partida (para el resumen del mes)."""
    compute()
    with _lock:
        return list(_cache.get("timeline") or [])


def brief():
    """Lo justo para la barra del menú (va en /api/status)."""
    r = compute()
    return {k: r[k] for k in ("prestige", "level", "xp", "need", "total")}
