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


def found_accounts():
    """Cuentas añadidas con «Buscar más cuentas» (o a mano): {steamid64: nombre}."""
    import json
    try:
        return json.loads(db.get_setting("cuentas_encontradas") or "{}")
    except ValueError:
        return {}


def save_found_accounts(d):
    import json
    db.set_setting("cuentas_encontradas", json.dumps(d, ensure_ascii=False))


def _db_accounts():
    """Cuentas que ya tienen partidas en la app (aunque Steam ya no las recuerde en este PC)."""
    return {r["my_steamid"]: r["my_name"] or r["my_steamid"] for r in db.q_all(
        "SELECT my_steamid, MAX(my_name) my_name FROM matches WHERE my_steamid LIKE '7656%' "
        "AND my_steamid NOT LIKE '765611900000%' GROUP BY my_steamid")}


def accounts():
    ex = excluded_ids()
    out = {}
    for src in (_db_accounts(), found_accounts(), local_steam_accounts()):   # el último nombre manda
        out.update(src)
    return {k: v for k, v in out.items() if k not in ex}


def match_counts():
    return {r["my_steamid"]: r["n"] for r in db.q_all(
        "SELECT my_steamid, COUNT(*) n FROM matches WHERE status='finished' GROUP BY my_steamid")}


def migrate_per_account():
    """Datos que antes eran uno para toda la app y ahora van por cuenta: se asignan una vez a la cuenta a
    la que pertenecían (el perfil de csstats, a la de sus partidas; el contador de dinero, a la de GSI)."""
    import json
    raw = db.get_setting("csstats_profile")
    if raw:
        r = db.q_all("SELECT my_steamid FROM matches WHERE source LIKE 'csstats%' GROUP BY my_steamid "
                     "ORDER BY COUNT(*) DESC LIMIT 1")
        sid = r[0]["my_steamid"] if r else db.get_setting("gsi_steamid")
        if sid:
            prof = json.loads(raw)
            prof["steamid"] = sid
            if not db.get_setting(f"csstats_profile:{sid}"):
                db.set_setting(f"csstats_profile:{sid}", json.dumps(prof, ensure_ascii=False))
            db.ex("DELETE FROM settings WHERE key='csstats_profile'")
    g = db.get_setting("gsi_steamid")
    for k in ("money_baseline", "money_baseline_prev"):
        v = db.get_setting(k)
        if v is not None and g:
            if db.get_setting(f"{k}:{g}") is None:
                db.set_setting(f"{k}:{g}", v)
            db.ex("DELETE FROM settings WHERE key=?", (k,))


def account_info():
    """Resumen de cada cuenta por separado (para las tarjetas de Configuración → Mi cuenta)."""
    out = {}
    for r in db.q_all("""SELECT my_steamid, COUNT(*) n, SUM(result='W') w, SUM(kills) k, SUM(deaths) d,
                                AVG(rating) rating, MAX(played_at) last
                         FROM matches WHERE status='finished' GROUP BY my_steamid"""):
        out[r["my_steamid"]] = {"matches": r["n"], "winrate": round(100 * (r["w"] or 0) / r["n"], 1) if r["n"] else None,
                                "kd": round(r["k"] / r["d"], 2) if r["d"] else None,
                                "rating": round(r["rating"], 2) if r["rating"] else None, "last": r["last"]}
    for r in db.q_all("""SELECT my_steamid, premier_new FROM matches m WHERE premier_new IS NOT NULL
                         AND played_at = (SELECT MAX(played_at) FROM matches x WHERE x.my_steamid = m.my_steamid
                                          AND x.premier_new IS NOT NULL)"""):
        out.setdefault(r["my_steamid"], {})["premier"] = r["premier_new"]
    for sid in out:
        out[sid]["csstats"] = bool(db.get_setting(f"csstats_profile:{sid}"))
    return out


def ensure_active():
    """La cuenta que se ve en la app. Si no hay ninguna elegida (o ya no está), la de la última partida
    en vivo y, si no, la que más partidas tiene."""
    acc = accounts()
    cur = db.active_account()
    if cur in acc:
        return cur
    counts = match_counts()
    g = db.get_setting("gsi_steamid")
    pick = g if g in acc and counts.get(g) else max(acc, key=lambda k: counts.get(k, 0), default=None)
    db.set_setting(db.ACTIVE_KEY, pick or "")
    return pick


def my_ids():
    ids = list(accounts())
    g = db.get_setting("gsi_steamid")
    if g and g not in ids:
        ids.insert(0, g)
    extra = db.get_setting("extra_steamids", "")
    ids += [x.strip() for x in extra.split(",") if x.strip()]
    ids += [i for i in found_accounts() if i not in ids]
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
    try:   # alturas del mapa para «Practicar dónde te matan» (de lo ya leído: no vuelve a leer la demo)
        from . import practica
        m = db.q1("SELECT map FROM matches WHERE id=?", (mid,))
        if m and m["map"]:
            practica.from_demo(path, m["map"])
    except Exception as e:
        print("[practica]", e)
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
    try:  # métricas del informe post-partida (intercambios, flashes, granadas sin usar… de los 10 jugadores)
        from . import informe
        informe.get(mid)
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
            from . import logros
            logros.check_async()           # ¿algún logro nuevo con esta partida?
            from . import clipextras
            clipextras.notify_highlights(mid)   # ¿una jugada para clip? (Configuración → Clips)
    except Exception:
        traceback.print_exc()
    try:  # resumen en Discord, solo si lo activaste (Configuración → Discord) y la partida es reciente
        from . import discord
        discord.auto_post(mid, m["played_at"])
    except Exception:
        traceback.print_exc()
    return {"ok": True, "match_id": mid, "message": "Importada" + (" (unida a la misma partida que ya tenías)" if twin else "")}


SPATIAL_VERSION = 5  # súbelo si cambia heat.analyze para recalcular las partidas
# 5: puntería con el rival a la vista (marca de «visto» de la demo), tiempo hasta el daño, mira al aparecer el
#    rival, counter-strafe por arma y precisión en ráfaga (db.with_spatial quita de las anteriores lo que cambió)


REANALYZE_FIELDS = ("kills", "deaths", "assists", "hs_kills", "damage", "utility_damage", "enemies_flashed", "mvps",
                    "score", "kast_rounds", "k2", "k3", "k4", "k5", "opening_kills", "opening_deaths", "rounds",
                    "demo_v")


def reanalyze(limit=None):
    """Vuelve a analizar las partidas cuya demo sigue en disco y se analizó con una versión anterior de
    demo.py (DEMO_VERSION): estadísticas, jugadores, rondas y armas, y después puntería, rating 3.0 e informe.
    Solo se cambian los datos que salen de la demo (la fecha, la fuente o el Premier de csstats/GSI se
    quedan). Devuelve cuántas se rehicieron."""
    from . import informe, winprob
    rows = db.q_all("""SELECT id, demo_file, premier_old, premier_new FROM matches WHERE demo_file IS NOT NULL
                       AND COALESCE(demo_v, 1) < ? ORDER BY played_at DESC""", (demo.DEMO_VERSION,))
    n = 0
    for m in rows:
        if limit is not None and n >= limit:
            break
        if not Path(m["demo_file"]).exists():
            continue
        mid = m["id"]
        try:
            res = demo.analyze(m["demo_file"], my_ids())
        except Exception as e:
            print("[reanálisis]", Path(m["demo_file"]).name, e)
            continue
        new = res["match"]
        upd = {k: new.get(k) for k in REANALYZE_FIELDS if k in new}
        if not m["premier_new"] and new.get("premier_new"):
            upd.update(premier_old=new.get("premier_old"), premier_new=new["premier_new"])
        with db.transaction() as c:
            c.execute(f"UPDATE matches SET {', '.join(k + '=?' for k in upd)} WHERE id=?", (*upd.values(), mid))
            for t in ("match_players", "rounds", "weapon_kills"):
                c.execute(f"DELETE FROM {t} WHERE match_id=?", (mid,))
            for rows_new, t in ((res["players"], "match_players"), (res["rounds"], "rounds"), (res["weapons"], "weapon_kills")):
                for r in rows_new:
                    r = {"match_id": mid, **r}
                    c.execute(f"INSERT INTO {t} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
        for step, fn in (("puntería", lambda: spatial_for(mid)), ("rating", lambda: winprob.apply(mid)),
                         ("informe", lambda: informe.get(mid))):
            try:
                fn()
            except Exception as e:
                print(f"[reanálisis] {mid} {step}:", e)
        n += 1
        print(f"[reanálisis] partida {mid} lista ({Path(m['demo_file']).name})")
    return n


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
        try:  # demos analizadas con una versión anterior (si siguen en disco)
            n = reanalyze()
            if n:
                print(f"[reanálisis] {n} partidas actualizadas")
        except Exception:
            traceback.print_exc()
        try:  # partidas con demo que aún tienen el rating 1.0 (o un rating 3.0 anterior)
            from . import winprob
            winprob.maybe_recalibrate()        # cada 25 partidas con repetición nuevas
            n = winprob.backfill()
            if n:
                print(f"[rating 3.0] {n} partidas recalculadas")
        except Exception:
            traceback.print_exc()
        try:  # métricas del informe post-partida de las partidas que aún no las tienen
            from . import informe
            n = informe.backfill()
            if n:
                print(f"[informe] {n} partidas medidas")
        except Exception:
            traceback.print_exc()
        while True:
            try:
                scan_now()
            except Exception:
                traceback.print_exc()
            try:  # partidas sin demo (csstats, FACEIT, en vivo): rating 3.0 estimado con el marcador
                from . import ratingest
                n = ratingest.backfill()
                if n:
                    print(f"[rating estimado] {n} partidas")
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
