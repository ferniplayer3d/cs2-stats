"""Miras de los jugadores, sacadas de las demos (apartado Binds → Miras).

CS2 guarda en la demo el código de la mira de cada jugador (CCSPlayerController.m_szCrosshairCodes: el mismo
que da Ajustes → Mira → Compartir). Al importar una demo se guarda en match_players.crosshair (demo.py); las
partidas importadas antes se leen en segundo plano si su demo sigue en el disco (~2 s cada una). Las de
profesionales (demos\\pro, apartado Lineups) se guardan en pro_miras al procesarlas.
El dibujo de la mira y la lectura del código se hacen en la página (static/binds.js).
"""
import threading
import time
from datetime import datetime
from pathlib import Path

from . import db

TICKS = [6000, 20000, 60000]       # momentos en que se lee (la última mira no vacía de cada jugador)
_state = {"running": False, "done": 0, "total": 0, "started": None}
_lock = threading.Lock()


def _ensure_table():
    db.ex("""CREATE TABLE IF NOT EXISTS pro_miras (steamid TEXT, name TEXT, team TEXT, code TEXT, map TEXT,
             demo TEXT, at TEXT, PRIMARY KEY (steamid, code))""")


def _sid(v):
    s = str(v or "").split(".")[0]
    return s if s and s not in ("0", "nan") else None


def read_demo(path, props=("crosshair_code",)):
    """{steamid: {"code", "name", ...}} con la última mira no vacía de cada jugador de la demo."""
    from .demoparse import DemoParser
    p = DemoParser(str(path))
    df = p.parse_ticks(list(props), ticks=TICKS)
    out = {}
    for r in (df.to_dict("records") if df is not None and len(df) else []):
        s, code = _sid(r.get("steamid")), str(r.get("crosshair_code") or "").strip()
        if s and code.startswith("CS"):
            out[s] = {"code": code, "name": r.get("name"), "team": r.get("team_clan_name") or None}
    return out


# ------------------------------------------------------------------ partidas ya importadas
def _pending():
    return db.q_all("""SELECT m.id, m.demo_file FROM matches m WHERE m.demo_file IS NOT NULL
                       AND EXISTS (SELECT 1 FROM match_players p WHERE p.match_id = m.id AND p.crosshair IS NULL)
                       ORDER BY m.played_at DESC""")


def backfill():
    with _lock:
        if _state["running"]:
            return
        _state.update(running=True, done=0, started=datetime.now().isoformat(timespec="seconds"))
    try:
        rows = [r for r in _pending() if Path(r["demo_file"]).exists()]
        _state["total"] = len(rows)
        for r in rows:
            try:
                codes = read_demo(r["demo_file"])
            except Exception as e:
                print("[miras]", Path(r["demo_file"]).name, str(e)[:120])
                codes = {}
            with db.transaction() as c:
                for s, v in codes.items():
                    c.execute("UPDATE match_players SET crosshair=? WHERE match_id=? AND steamid=?", (v["code"], r["id"], s))
                # los que no tenían mira (o la demo no se pudo leer) quedan en blanco: no se vuelve a intentar
                c.execute("UPDATE match_players SET crosshair='' WHERE match_id=? AND crosshair IS NULL", (r["id"],))
            _state["done"] += 1
            time.sleep(0.3)                # deja respirar al resto de la app (lee la demo entera)
    finally:
        _state["running"] = False


def backfill_async(delay=0):
    def run():
        if delay:
            time.sleep(delay)
        try:
            backfill()
        except Exception as e:
            print("[miras]", e)
    threading.Thread(target=run, name="miras", daemon=True).start()


# ------------------------------------------------------------------ profesionales
def save_pro(path, map_name, key):
    """Al procesar una demo de demos\\pro (lineups.py): guarda la mira de cada jugador."""
    _ensure_table()
    try:
        codes = read_demo(path, ("crosshair_code", "team_clan_name"))
    except Exception as e:
        print("[miras pro]", Path(path).name, str(e)[:120])
        return 0
    now = datetime.now().isoformat(timespec="seconds")
    with db.transaction() as c:
        for s, v in codes.items():
            c.execute("INSERT OR REPLACE INTO pro_miras (steamid, name, team, code, map, demo, at) VALUES (?,?,?,?,?,?,?)",
                      (s, v["name"], v["team"], v["code"], map_name, key, now))
    return len(codes)


# ------------------------------------------------------------------ lo que ve la página
def summary(my_ids):
    _ensure_table()
    ids = [str(x) for x in my_ids if x]
    ph = ",".join("?" * len(ids)) or "''"
    mine = db.q(f"""SELECT p.crosshair code, COUNT(*) n, MIN(m.played_at) first, MAX(m.played_at) last,
                       AVG(p.rating) rating, AVG(p.adr) adr,
                       SUM(p.hs_kills) hs, SUM(p.kills) k,
                       SUM(CASE WHEN m.result='W' THEN 1 ELSE 0 END) w, SUM(CASE WHEN m.result IN ('W','L','T') THEN 1 ELSE 0 END) played
                    FROM match_players p JOIN matches m ON m.id = p.match_id
                    WHERE p.steamid IN ({ph}) AND p.crosshair LIKE 'CS%'
                    GROUP BY p.crosshair ORDER BY last DESC""", ids)
    for x in mine:
        x["hs_pct"] = round(100 * x.pop("hs") / x["k"], 1) if x["k"] else None
        x["win"] = round(100 * x.pop("w") / x["played"], 1) if x["played"] else None
        x["rating"] = round(x["rating"], 2) if x["rating"] is not None else None
        x["adr"] = round(x["adr"], 1) if x["adr"] is not None else None
    # Jugadores de tus partidas: su última mira, cuántas veces has jugado con ellos y si fueron compañeros
    people = db.q(f"""SELECT p.steamid, p.crosshair code, p.name, m.played_at last, x.n, x.mates
                      FROM match_players p JOIN matches m ON m.id = p.match_id
                      JOIN (SELECT p2.steamid, COUNT(*) n, SUM(p2.my_team) mates, MAX(m2.played_at) lastp
                            FROM match_players p2 JOIN matches m2 ON m2.id = p2.match_id
                            WHERE p2.crosshair LIKE 'CS%' AND p2.steamid NOT IN ({ph})
                            GROUP BY p2.steamid) x ON x.steamid = p.steamid AND x.lastp = m.played_at
                      WHERE p.crosshair LIKE 'CS%'
                      ORDER BY x.n DESC, m.played_at DESC LIMIT 300""", ids)
    seen, plist = set(), []
    for x in people:
        if x["steamid"] in seen:
            continue
        seen.add(x["steamid"])
        plist.append(x)
    popular = db.q(f"""SELECT crosshair code, COUNT(DISTINCT steamid) players FROM match_players
                       WHERE crosshair LIKE 'CS%' AND steamid NOT IN ({ph})
                       GROUP BY crosshair HAVING players >= 2 ORDER BY players DESC LIMIT 12""", ids)
    pros = db.q("SELECT steamid, name, team, code, map, at FROM pro_miras ORDER BY at DESC, name LIMIT 200")
    pending = 0
    if not _state["running"]:
        try:
            pending = sum(1 for r in _pending() if Path(r["demo_file"]).exists())
        except Exception:
            pending = 0
    return {"mine": mine, "people": plist, "popular": popular, "pros": pros,
            "status": {**_state, "pending": pending}}
