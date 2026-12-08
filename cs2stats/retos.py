"""Retos semanales (Extras → Retos de la semana): 5 retos nuevos cada lunes que dan XP extra para tu nivel.

Los retos de cada semana salen siempre iguales para la misma cuenta (se eligen con la fecha del lunes y la
cuenta), así que no hace falta guardarlos: se recalculan con tus partidas de esa semana. Cada semana hay
2 fáciles, 2 medios y 1 difícil. El reto se da por hecho en la partida en la que lo cumples, y esa partida
se lleva la XP del reto (cs2stats/xp.py).
"""
import hashlib
import random
from datetime import datetime, timedelta

from . import db

REWARD = {0: 5000, 1: 10000, 2: 20000}           # fácil, medio, difícil (una partida media da ~25.000)
DIFF = ["Fácil", "Medio", "Difícil"]
PLAN = (0, 0, 1, 1, 2)

# id, texto ({0} = objetivo), tipo de cálculo, objetivos por dificultad, columnas que necesita
#   sum:<col>     suma de la semana
#   best:<expr>   mejor partida de la semana
#   wins / streak / maps / matches: especiales
POOL = [
    ("wins", "Gana {0} partidas", "wins", (3, 5, 8)),
    ("matches", "Juega {0} partidas", "matches", (5, 8, 12)),
    ("kills", "Haz {0} bajas", "sum:kills", (80, 130, 200)),
    ("assists", "Haz {0} asistencias", "sum:assists", (15, 25, 40)),
    ("multi", "Haz {0} rondas de 3 bajas o más", "sum:multi", (3, 5, 8)),
    ("mvps", "Consigue {0} MVPs", "sum:mvps", (8, 15, 25)),
    ("clutch", "Gana {0} clutches", "sum:clutch_won", (1, 2, 4)),
    ("streak", "Gana {0} partidas seguidas", "streak", (2, 3, 4)),
    ("maps", "Gana en {0} mapas distintos", "maps", (2, 3, 4)),
    ("util", "Haz {0} de daño con granadas", "sum:utility_damage", (500, 900, 1500)),
    ("flash", "Ciega a {0} enemigos", "sum:enemies_flashed", (15, 25, 40)),
    ("entry", "Gana {0} duelos iniciales", "sum:opening_kills", (10, 16, 25)),
    ("kills_match", "Haz {0} bajas en una partida", "best:kills", (22, 27, 32)),
    ("kd_match", "Acaba una partida con un K/D de {0} o más", "best:kd", (1.5, 2.0, 2.5)),
    ("adr_match", "Consigue {0} de ADR en una partida", "best:adr", (95, 115, 135)),
    ("hs_match", "Acaba una partida con un {0} % de bajas a la cabeza (10 bajas o más)", "best:hs", (50, 60, 70)),
]
BY_ID = {p[0]: p for p in POOL}
COLS = "id, map, played_at, result, kills, deaths, assists, hs_kills, damage, rounds, mvps, k3, k4, k5, clutch_won, " \
       "utility_damage, enemies_flashed, opening_kills"


def monday(d):
    d = d if isinstance(d, datetime) else datetime.fromisoformat(str(d))
    return (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def pick(week_start, account=None):
    """Los 5 retos de la semana que empieza en week_start (lunes)."""
    account = account if account is not None else (db.active_account() or "")
    seed = int(hashlib.sha1(f"{week_start:%Y-%m-%d}|{account}".encode()).hexdigest()[:12], 16)
    rnd = random.Random(seed)
    ids = [p[0] for p in POOL]
    rnd.shuffle(ids)
    # que no salgan dos de la misma familia (p. ej. «bajas» y «bajas en una partida»)
    fam = {"kills_match": "kills", "wins": "wins", "streak": "wins", "maps": "wins"}
    chosen, fams = [], set()
    for i in ids:
        f = fam.get(i, i)
        if f in fams:
            continue
        chosen.append(i)
        fams.add(f)
        if len(chosen) == len(PLAN):
            break
    return [(BY_ID[i], d) for i, d in zip(chosen, PLAN)]


def _val(kind, m):
    if kind == "multi":
        return (m["k3"] or 0) + (m["k4"] or 0) + (m["k5"] or 0)
    if kind == "kd":
        return (m["kills"] or 0) / max(1, m["deaths"] or 0)
    if kind == "adr":
        return (m["damage"] / m["rounds"]) if m["damage"] is not None and m["rounds"] else None
    if kind == "hs":
        return 100 * m["hs_kills"] / m["kills"] if m["hs_kills"] is not None and (m["kills"] or 0) >= 10 else None
    return m[kind]


def run(chal, diff, matches):
    """Progreso de un reto con las partidas de la semana (en orden). Devuelve (valor, objetivo, partida que lo cumplió)."""
    _, _, how, goals = chal
    goal = goals[diff]
    val, done_at, streak, maps = 0, None, 0, set()
    for m in matches:
        if how == "wins":
            val += m["result"] == "W"
        elif how == "matches":
            val += 1
        elif how == "streak":
            streak = streak + 1 if m["result"] == "W" else 0
            val = max(val, streak)
        elif how == "maps":
            if m["result"] == "W" and m["map"]:
                maps.add(m["map"])
            val = len(maps)
        elif how.startswith("sum:"):
            val += _val(how[4:], m) or 0
        elif how.startswith("best:"):
            v = _val(how[5:], m)
            if v is not None:
                val = max(val, v)
        if done_at is None and val >= goal:
            done_at = m["id"]
    return val, goal, done_at


def week_bonus(matches):
    """{match_id: XP de retos cumplidos en esa partida} para una lista de partidas (de varias semanas)."""
    weeks = {}
    for m in matches:
        try:
            weeks.setdefault(monday(m["played_at"]), []).append(m)
        except (TypeError, ValueError):
            continue
    acc = db.active_account() or ""
    out = {}
    for ws, ms in weeks.items():
        for chal, d in pick(ws, acc):
            _, _, done = run(chal, d, ms)
            if done:
                out[done] = out.get(done, 0) + REWARD[d]
    return out


def _matches(since=None, until=None):
    where, args = ["status='finished'", "COALESCE(mode,'') NOT IN ('custom')"], []
    if since:
        where.append("played_at >= ?")
        args.append(since.isoformat(timespec="seconds"))
    if until:
        where.append("played_at < ?")
        args.append(until.isoformat(timespec="seconds"))
    # Los niveles pueden estar reiniciados: los retos cuentan igual, pero la XP solo después del reinicio
    return db.q(f"SELECT {COLS} FROM matches WHERE {' AND '.join(where)} ORDER BY played_at", args)


def panel(now=None):
    now = now or datetime.now()
    ws = monday(now)
    ms = _matches(ws, ws + timedelta(days=7))
    items = []
    for chal, d in pick(ws):
        val, goal, done = run(chal, d, ms)
        done_m = next((m for m in ms if m["id"] == done), None)
        items.append({"id": chal[0], "text": chal[1], "goal": goal, "value": round(val, 2) if isinstance(val, float) else val,
                      "diff": d, "diff_label": DIFF[d], "xp": REWARD[d], "done": bool(done),
                      "done_at": {"match_id": done, "date": done_m["played_at"], "map": done_m["map"]} if done_m else None})
    # Semanas anteriores (las 8 últimas)
    hist = []
    for k in range(1, 9):
        w = ws - timedelta(days=7 * k)
        wm = _matches(w, w + timedelta(days=7))
        if not wm:
            hist.append({"week": w.isoformat(timespec="seconds"), "matches": 0, "done": 0, "xp": 0})
            continue
        done = [(c, d) for c, d in pick(w) if run(c, d, wm)[2]]
        hist.append({"week": w.isoformat(timespec="seconds"), "matches": len(wm), "done": len(done),
                     "xp": sum(REWARD[d] for _, d in done)})
    end = ws + timedelta(days=7)
    return {"week": ws.isoformat(timespec="seconds"), "ends": end.isoformat(timespec="seconds"),
            "left_hours": max(0, round((end - now).total_seconds() / 3600)), "matches": len(ms), "items": items,
            "xp_done": sum(i["xp"] for i in items if i["done"]), "xp_total": sum(i["xp"] for i in items),
            "history": hist}
