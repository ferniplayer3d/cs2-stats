"""Importa demos a la base de datos (manual o escaneando carpetas en segundo plano)."""
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from . import db, demo
from .config import demo_folders, local_steam_accounts

status = {"running": False, "current": None, "queue": 0, "last_message": None,
          "stage": None, "stage_at": None, "stage_match": None}  # stage: analyze | spatial
_lock = threading.Lock()


def excluded_ids():
    """Cuentas que no quieres en la app (se ignoran en demos, GSI y ajustes)."""
    return {x.strip() for x in db.get_setting("excluded_steamids", "").split(",") if x.strip()}


def accounts():
    ex = excluded_ids()
    return {k: v for k, v in local_steam_accounts().items() if k not in ex}


def my_ids():
    ids = list(accounts())
    g = db.get_setting("gsi_steamid")
    if g and g not in ids:
        ids.insert(0, g)
    extra = db.get_setting("extra_steamids", "")
    ids += [x.strip() for x in extra.split(",") if x.strip()]
    ex = excluded_ids()
    return [i for i in ids if i not in ex]


def _find_gsi_twin(m):
    """Partida GSI con el mismo mapa y marcador cerca en el tiempo."""
    cands = db.q("""SELECT * FROM matches WHERE source IN ('gsi', 'csstats') AND demo_file IS NULL
                    AND map=? AND my_score=? AND enemy_score=?""",
                 (m["map"], m["my_score"], m["enemy_score"]))
    t = datetime.fromisoformat(m["played_at"])
    best = None
    for c in cands:
        # Mismo marcador no basta: tus kills y muertes también deben coincidir
        if c["status"] == "finished" and (abs((c["kills"] or 0) - m["kills"]) > 1
                                          or abs((c["deaths"] or 0) - m["deaths"]) > 1):
            continue
        try:
            dt = abs(datetime.fromisoformat(c["ended_at"] or c["played_at"]) - t)
        except Exception:
            continue
        if dt < timedelta(days=4) and (best is None or dt < best[0]):
            best = (dt, c)
    return best[1] if best else None


def import_demo(path):
    path = str(Path(path).resolve())
    done = db.q1("SELECT * FROM imported_files WHERE path=?", (path,))
    if done and done["status"] == "ok":
        return {"ok": True, "match_id": done["match_id"], "message": "Ya estaba importada"}
    # La misma demo en otra carpeta (p. ej. descargada por la app y también por CS2)
    twin_file = db.q1("SELECT match_id FROM imported_files WHERE status='ok' AND path LIKE ? AND path != ?",
                      ("%\\" + Path(path).name, path))
    if twin_file:
        db.insert("imported_files", {"path": path, "status": "ok", "message": "copia de otra demo ya importada",
                                     "match_id": twin_file["match_id"], "at": datetime.now().isoformat()}, replace=True)
        return {"ok": True, "match_id": twin_file["match_id"], "message": "Ya estaba importada (otra copia)"}
    status.update(stage="analyze", stage_at=time.time())
    try:
        res = demo.analyze(path, my_ids())
    except Exception as e:
        msg = str(e) or e.__class__.__name__
        status.update(stage=None)
        traceback.print_exc()
        db.insert("imported_files", {"path": path, "status": "error", "message": msg,
                                     "match_id": None, "at": datetime.now().isoformat()}, replace=True)
        return {"ok": False, "message": msg}

    m = res["match"]
    m["demo_file"] = path
    m["status"] = "finished"
    twin = _find_gsi_twin(m)
    with db.transaction() as c:
        if twin:
            mid = twin["id"]
            m["source"] = "csstats+demo" if twin["source"] == "csstats" else "gsi+demo"
            m["played_at"] = twin["played_at"]  # la fecha de la demo es la de descarga
            # y el final real es el que apuntó GSI (la demo solo trae la hora de inicio; antes se ponía esa y
            # la partida «acababa» antes de empezar, y la lista en vivo de la siguiente se llenaba con sus jugadores)
            if twin.get("ended_at") and twin["ended_at"] > (twin["played_at"] or ""):
                m["ended_at"] = twin["ended_at"]
            if twin.get("premier_new") and not m.get("premier_new"):
                m["premier_old"], m["premier_new"] = twin["premier_old"], twin["premier_new"]
            if m.get("mode") in (None, "unknown") and twin.get("mode") not in (None, "unknown"):
                m["mode"] = twin["mode"]  # la demo no siempre dice el modo; csstats sí
            sets = ", ".join(f"{k}=?" for k in m)
            c.execute(f"UPDATE matches SET {sets} WHERE id=?", (*m.values(), mid))
        else:
            m["source"] = "demo"
            cols = ", ".join(m)
            c.execute(f"INSERT INTO matches ({cols}) VALUES ({', '.join('?' * len(m))})", tuple(m.values()))
            mid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        for t in ("match_players", "rounds", "weapon_kills"):
            c.execute(f"DELETE FROM {t} WHERE match_id=?", (mid,))
        for rows, t in ((res["players"], "match_players"), (res["rounds"], "rounds"), (res["weapons"], "weapon_kills")):
            for r in rows:
                r = {"match_id": mid, **r}
                c.execute(f"INSERT INTO {t} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
        c.execute("INSERT OR REPLACE INTO imported_files (path, status, message, match_id, at) VALUES (?,?,?,?,?)",
                  (path, "ok", "fusionada" if twin else "ok", mid, datetime.now().isoformat()))
    status.update(stage="spatial", stage_at=time.time(), stage_match=mid)
    try:
        db.ex("DELETE FROM match_spatial WHERE match_id=?", (mid,))
        spatial_for(mid)  # mapas de calor y aim, listos al abrir la partida
    except Exception:
        traceback.print_exc()
    finally:
        status.update(stage=None, stage_match=None)
    try:  # repetición 2D, guardada aparte para que no se pierda al borrar la demo
        from . import replay
        replay.ensure(mid)
    except Exception:
        traceback.print_exc()
    try:  # rating 3.0 (necesita la repetición: probabilidad de ganar la ronda en cada momento)
        from . import winprob
        if winprob.apply(mid):
            m["rating"] = (db.q1("SELECT rating FROM matches WHERE id=?", (mid,)) or {}).get("rating", m.get("rating"))
    except Exception:
        traceback.print_exc()
    try:  # aviso de Windows: solo para partidas recientes (no al importar demos antiguas)
        played = datetime.fromisoformat(m["played_at"])
        if (datetime.now() - played).total_seconds() < 24 * 3600:
            from . import analysis, utils_extra
            res_txt = {"W": "Victoria", "L": "Derrota", "T": "Empate"}.get(m.get("result"), "")
            tip = analysis.tip_line(mid)   # el consejo principal del informe post-partida
            utils_extra.notify_async("Partida lista · CS2 STATS",
                                     f"{(m.get('map') or '').replace('de_', '').title()} {m.get('my_score')}–{m.get('enemy_score')} "
                                     f"({res_txt}) · rating {m.get('rating')} · {m.get('kills')}/{m.get('deaths')}. "
                                     + (f"{tip} " if tip else "") + "Informe completo en Análisis → Post-partida.")
            analysis.tilt_check_async()
    except Exception:
        traceback.print_exc()
    return {"ok": True, "match_id": mid, "message": "Importada" + (" (unida a la misma partida que ya tenías)" if twin else "")}


SPATIAL_VERSION = 4  # súbelo si cambia heat.analyze para recalcular las partidas


def spatial_for(match_id):
    """Mapas de calor + aim de una partida (se calcula de su demo y se guarda)."""
    import json
    row = db.q1("SELECT version FROM match_spatial WHERE match_id=?", (match_id,))
    if row:   # ya descodificado en memoria si no ha cambiado (no modificar lo devuelto)
        row = {"id": int(match_id), "sver": row["version"]}
        row["data"] = db.with_spatial([dict(row)], source=None)[0]["data"]
    if row and row["sver"] == SPATIAL_VERSION:
        return row["data"]
    m = db.q1("SELECT demo_file, map, my_steamid, my_name FROM matches WHERE id=?", (match_id,))
    if not m:
        return None
    if row and m["demo_file"] and not Path(m["demo_file"]).exists():
        return row["data"]  # la demo se borró (límite de 10): se usa lo ya analizado
    from . import heat
    if not m["demo_file"] or not Path(m["demo_file"]).exists():
        # Sin demo: lo registrado en vivo (se calcula al momento, también durante la partida)
        ev = db.q("SELECT * FROM gsi_events WHERE match_id=? ORDER BY ts", (match_id,))
        if not ev:
            return None
        return heat.from_gsi(ev, m["map"], m["my_steamid"], m["my_name"])
    data = heat.analyze(m["demo_file"], m["map"])
    db.insert("match_spatial", {"match_id": match_id, "version": SPATIAL_VERSION,
                                "data": json.dumps(data, separators=(",", ":"))}, replace=True)
    return data


STABLE_SECONDS = 10      # una demo se importa cuando lleva este tiempo sin cambiar (descarga terminada)
FAST_EVERY = 8           # con CS2 abierto se mira la carpeta replays cada pocos segundos


def pending_demos():
    seen = {r["path"] for r in db.q("SELECT path FROM imported_files")}
    out = []
    for folder in demo_folders():
        for f in folder.glob("*.dem"):
            rp = str(f.resolve())
            # Espera a que la descarga termine (sin cambios en los últimos STABLE_SECONDS)
            if rp not in seen and time.time() - f.stat().st_mtime > STABLE_SECONDS:
                out.append(f)
    return sorted(out, key=lambda f: f.stat().st_mtime)


def import_csstats_file(path):
    from . import csstats_import
    path = Path(path).resolve()
    src = path.read_text(encoding="utf-8", errors="ignore")
    r = csstats_import.import_html(src)
    db.insert("imported_files", {"path": str(path), "status": "csstats", "message": r["message"],
                                 "match_id": None, "at": str(path.stat().st_mtime)}, replace=True)
    return r


def scan_csstats():
    """Importa páginas de csstats nuevas o modificadas en la carpeta csstats/."""
    from .config import CSSTATS_DIR
    for f in sorted(CSSTATS_DIR.glob("*.htm*"), key=lambda f: f.stat().st_mtime):
        rec = db.q1("SELECT at FROM imported_files WHERE path=?", (str(f.resolve()),))
        if rec and rec["at"] == str(f.stat().st_mtime):
            continue
        try:
            r = import_csstats_file(f)
            status["last_message"] = r["message"]
            print("[csstats]", f.name, "->", r["message"])
        except Exception as e:
            print("[csstats]", f.name, "error:", e)
            db.insert("imported_files", {"path": str(f.resolve()), "status": "error", "message": str(e),
                                         "match_id": None, "at": str(f.stat().st_mtime)}, replace=True)


def scan_now():
    if not _lock.acquire(blocking=False):
        return False
    try:
        scan_csstats()
        files = pending_demos()
        status.update(running=True, queue=len(files))
        for i, f in enumerate(files):
            status.update(current=f.name, queue=len(files) - i)
            r = import_demo(f)
            status["last_message"] = f"{f.name}: {r['message']}"
            print("[demos]", status["last_message"])
        return True
    finally:
        status.update(running=False, current=None, queue=0)
        _lock.release()


def backfill_weapon_aim():
    """Rellena con las demos que siguen en disco lo que se añadió después de importarlas:
    disparos/impactos por arma y la economía de cada ronda."""
    from . import demo
    rows = db.q("""SELECT f.path, f.match_id FROM imported_files f WHERE f.status='ok' AND f.match_id IS NOT NULL
                   AND (NOT EXISTS (SELECT 1 FROM weapon_kills w WHERE w.match_id=f.match_id AND w.shots IS NOT NULL)
                        OR NOT EXISTS (SELECT 1 FROM rounds r WHERE r.match_id=f.match_id AND r.team_equip IS NOT NULL))""")
    done = set()
    for r in rows:
        if r["match_id"] in done or not Path(r["path"]).exists():
            continue
        try:
            res = demo.analyze(Path(r["path"]), my_ids())
        except Exception as e:
            print("[armas]", Path(r["path"]).name, e)
            continue
        with db.transaction() as c:
            for t, rows_new in (("weapon_kills", res["weapons"]), ("rounds", res["rounds"])):
                c.execute(f"DELETE FROM {t} WHERE match_id=?", (r["match_id"],))
                for w in rows_new:
                    w = {"match_id": r["match_id"], **w}
                    c.execute(f"INSERT INTO {t} ({', '.join(w)}) VALUES ({', '.join('?' * len(w))})", tuple(w.values()))
        done.add(r["match_id"])
        print("[demos] datos añadidos (armas y economía):", Path(r["path"]).name)
    return len(done)


def start_background(interval=60):
    def loop():
        try:
            backfill_weapon_aim()
        except Exception:
            traceback.print_exc()
        try:  # repeticiones 2D de las demos que siguen en disco
            from . import replay
            for r in db.q("SELECT id, demo_file FROM matches WHERE demo_file IS NOT NULL"):
                if Path(r["demo_file"]).exists() and not replay.available(r["id"]):
                    replay.ensure(r["id"])
                    print("[replay] listo:", r["id"])
        except Exception:
            traceback.print_exc()
        try:  # partidas con demo que aún tienen el rating 1.0
            from . import winprob
            n = winprob.backfill()
            if n:
                print(f"[rating 3.0] {n} partidas recalculadas")
        except Exception:
            traceback.print_exc()
        while True:
            try:
                scan_now()
            except Exception:
                traceback.print_exc()
            time.sleep(interval)

    def fast_loop():
        """Mientras juegas: en cuanto descargas la repetición desde CS2, se analiza (sin esperar 10 minutos)."""
        from .procs import is_running
        while True:
            time.sleep(FAST_EVERY)
            try:
                if is_running("cs2.exe") and pending_demos():
                    scan_now()
            except Exception:
                traceback.print_exc()

    threading.Thread(target=loop, daemon=True, name="demo-scanner").start()
    threading.Thread(target=fast_loop, daemon=True, name="demo-fast-watch").start()


def retry_errors():
    db.ex("DELETE FROM imported_files WHERE status='error'")
