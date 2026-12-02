"""Progreso del procesado de tu última partida: de los datos en vivo (GSI) a la demo analizada.

Pasos: termina la partida -> cierras CS2 -> la app pide la demo a Steam -> la descarga ->
la importa y analiza -> calcula mapas de calor y puntería -> listo (la barra desaparece).
"""
import threading
import time
from datetime import datetime, timedelta

from . import autodemo, config, db, importer

DEMO_MODES = {"competitive", "premier", "scrimcomp2v2", "wingman"}  # partidas de las que Valve guarda demo
GIVE_UP_HOURS = 6
_cache = {}


def _running(exe, ttl=15):
    hit = _cache.get(exe)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = autodemo._running(exe)
    _cache[exe] = (time.time(), val)
    return val


def _kick_search():
    """Si la partida espera su demo y CS2 ya está cerrado, no esperes a la búsqueda de cada 10 minutos."""
    if config.PORT != 3030 or autodemo.status["running"] or db.get_setting("autodemo_enabled", "1") != "1":
        return
    last = autodemo.status.get("last_run")
    if last and (datetime.now() - datetime.fromisoformat(last)).total_seconds() < 120:
        return
    threading.Thread(target=autodemo.run_once, daemon=True, name="autodemo-kick").start()


def last_match_progress():
    m = db.q1("""SELECT id, map, mode, status, source, demo_file, my_score, enemy_score, played_at, ended_at
                 FROM matches WHERE source != 'csstats' ORDER BY COALESCE(ended_at, played_at) DESC LIMIT 1""")
    if not m or m["status"] == "live":
        return {"show": False}
    # Partidas recientes (registradas en vivo) que aún esperan su demo: la cola que se procesa una tras otra
    since = (datetime.now() - timedelta(hours=GIVE_UP_HOURS)).isoformat(timespec="seconds")
    modes = ",".join(f"'{x}'" for x in DEMO_MODES)
    waiting = db.q1(f"""SELECT COUNT(*) n FROM matches WHERE source='gsi' AND status='finished' AND demo_file IS NULL
                        AND mode IN ({modes}) AND COALESCE(ended_at, played_at) >= ?""", (since,))["n"]
    base = {"show": True, "match_id": m["id"], "map": m["map"], "score": f"{m['my_score']}–{m['enemy_score']}",
            "played_at": m["played_at"], "queue": waiting}
    ist = importer.status
    if ist.get("stage") == "spatial" and ist.get("stage_match") == m["id"]:
        return {**base, "pct": 92, "step": "Generando mapas de calor y puntería"}
    if m["demo_file"]:  # demo importada y (si tocaba) mapas de calor ya hechos
        return {"show": False, "done": True, "match_id": m["id"]}
    if (m["mode"] or "") not in DEMO_MODES and not m["demo_file"]:
        return {"show": False}  # deathmatch, casual…: Valve no guarda demo
    ended = datetime.fromisoformat(m["ended_at"] or m["played_at"])
    age_h = (datetime.now() - ended).total_seconds() / 3600
    if age_h > GIVE_UP_HOURS:
        return {"show": False}

    # ¿Valve ya no tiene la demo? (búsqueda hecha después de la partida)
    t = int(ended.timestamp())
    bad = db.q1("""SELECT status, message FROM auto_demos WHERE status IN ('caducada', 'error')
                   AND matchtime BETWEEN ? AND ? ORDER BY at DESC LIMIT 1""", (t - 90 * 60, t + 600))
    if bad:
        return {**base, "pct": 100, "failed": True, "step": f"No se pudo conseguir la demo ({bad['message']})"}

    if ist.get("stage") == "analyze":
        el = time.time() - (ist.get("stage_at") or time.time())
        return {**base, "pct": round(72 + min(16, el / 45 * 16)), "step": "Analizando la demo"}
    if ist.get("running") or importer.pending_demos():
        return {**base, "pct": 70, "step": "Demo descargada: preparando el análisis"}
    ad = autodemo.status
    if ad.get("downloading"):
        p = ad.get("progress") or 0
        return {**base, "pct": round(20 + p * 0.48), "step": f"Descargando la demo de Valve · {p}%"}
    if ad.get("running"):
        return {**base, "pct": 15, "step": "Pidiendo tu demo a Steam"}
    if _running("cs2.exe"):
        n = max(len(autodemo.queue.get("codes") or []), waiting)
        if n > 1:
            return {**base, "pct": 5, "queue": n,
                    "step": f"{n} partidas en cola: descárgalas en CS2 y las analizo al momento, o al cerrar CS2 van solas"}
        return {**base, "pct": 5, "step": "Descárgala en CS2 (Ver → Tus partidas) y la analizo al momento"}
    if not _running("steam.exe"):
        return {**base, "pct": 5, "step": "Abre Steam para descargar la demo"}
    _kick_search()
    nxt = ""
    if ad.get("last_run"):
        mins = max(0, 10 - (datetime.now() - datetime.fromisoformat(ad["last_run"])).total_seconds() / 60)
        nxt = f" (próxima búsqueda en {round(mins)} min)" if mins >= 1 else ""
    return {**base, "pct": 10, "step": "Valve está preparando la demo" + nxt}
