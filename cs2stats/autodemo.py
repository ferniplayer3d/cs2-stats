"""Descarga automática de tus demos de CS2.

1. Pide al Game Coordinator (vía tu Steam abierto) tus partidas recientes — sin claves.
2. Si configuraste la Steam Web API, además recorre tus códigos de partida nuevos, para
   no perder ninguna aunque juegues muchas seguidas.
3. Descarga cada demo de los servidores de Valve (replayNNN.valve.net), la descomprime en
   demos\\ y el escáner de la app la importa y analiza sola.

El Game Coordinator solo se consulta con CS2 cerrado (para no interferir con tu partida).
"""
import bz2
import json
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from . import db, webapi
from .config import ROOT, UPLOAD_DIR, cs2_game_dir

status = {"running": False, "last_run": None, "message": None, "downloading": None, "progress": None}
_lock = threading.Lock()

db.ex("""CREATE TABLE IF NOT EXISTS auto_demos (
    reservationid TEXT PRIMARY KEY, filename TEXT, status TEXT, message TEXT,
    matchtime INTEGER, source TEXT, at TEXT)""")


def _running(exe):
    # Solo lee la lista de procesos de Windows: no toca CS2 ni Steam (ver procs.py)
    from .procs import is_running
    return is_running(exe)


def _gc(args):
    r = subprocess.run([sys.executable, "-m", "cs2stats.steamgc", *map(str, args)], cwd=str(ROOT),
                       capture_output=True, text=True, timeout=90, creationflags=0x08000000)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "error": (r.stderr or r.stdout or "sin respuesta").strip()[-300:]}


def filename(info):
    return f"match730_{info['reservationid']:021d}_{info['tv_port']:010d}_{info['server']}.dem"


def url(info):
    return info.get("url") or (f"http://replay{info['server']}.valve.net/730/"
                               f"{info['reservationid']:021d}_{info['tv_port']:010d}.dem.bz2")


def _have(fname):
    folders = [UPLOAD_DIR]
    d = cs2_game_dir()
    if d:
        folders.append(d / "replays")
    if any((f / fname).exists() for f in folders):
        return True
    return bool(db.q1("SELECT 1 FROM imported_files WHERE path LIKE ?", ("%" + fname,)))


def _download(info):
    fname = filename(info)
    dest = UPLOAD_DIR / fname
    part = dest.with_suffix(".part")
    status["downloading"] = fname
    req = urllib.request.Request(url(info), headers={"User-Agent": "cs2stats-local"})
    with urllib.request.urlopen(req, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        dec = bz2.BZ2Decompressor()
        done = 0
        with open(part, "wb") as out:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                done += len(chunk)
                status["progress"] = round(100 * done / total) if total else None
                out.write(dec.decompress(chunk))
    part.replace(dest)
    if info.get("raw"):
        (UPLOAD_DIR / (fname + ".info")).write_bytes(bytes.fromhex(info["raw"]))
    return dest


MAX_DEMOS = 10


def prune_demos(keep=MAX_DEMOS):
    """Deja en demos\\ solo las `keep` demos más recientes (por fecha de la partida).

    Las partidas borradas no pierden nada: sus estadísticas, mapas de calor y puntería ya
    están guardados en la base de datos. CS2 gestiona su propia carpeta replays\\ (no se toca).
    """
    from . import proto
    files = []
    for f in UPLOAD_DIR.glob("*.dem"):
        t = f.stat().st_mtime
        info = Path(str(f) + ".info")
        if info.exists():
            try:
                t = proto.match_info(info.read_bytes()).get("matchtime") or t
            except Exception:
                pass
        files.append((t, f))
    files.sort(reverse=True)
    removed = []
    for _, f in files[keep:]:
        # Solo si ya está importada (si no, se perderían sus datos)
        if not db.q1("SELECT 1 FROM imported_files WHERE path=? AND status='ok'", (str(f.resolve()),)):
            continue
        try:
            f.unlink()
            Path(str(f) + ".info").unlink(missing_ok=True)
            removed.append(f.name)
        except OSError:
            pass
    if removed:
        print("[demos] borradas por antigüedad:", ", ".join(removed))
    return removed


def _record(info, st, msg, source):
    db.insert("auto_demos", {"reservationid": str(info.get("reservationid")), "filename": filename(info),
                             "status": st, "message": msg, "matchtime": info.get("matchtime"),
                             "source": source, "at": datetime.now().isoformat(timespec="seconds")}, replace=True)


def run_once(force=False):
    if not _lock.acquire(blocking=False):
        return
    try:
        status["running"] = True
        status["last_run"] = datetime.now().isoformat(timespec="seconds")
        if db.get_setting("autodemo_enabled", "1") != "1" and not force:
            status["message"] = "Descarga automática desactivada"
            return
        if not _running("steam.exe"):
            status["message"] = "Steam está cerrado: ábrelo para buscar demos nuevas"
            return
        if _running("cs2.exe"):
            # Probado: con CS2 abierto Steam entrega las respuestas del GC al juego, no a la app.
            # Mientras juegas, la demo se descarga con el botón de CS2 y la app la analiza al momento.
            status["message"] = ("CS2 está abierto: descarga la repetición desde CS2 (Ver → Tus partidas) y la "
                                 "analizo al momento, o la buscaré yo cuando cierres CS2")
            return

        found = {}
        r = _gc(["recent"])
        if not r.get("ok"):
            status["message"] = "Game Coordinator: " + r.get("error", "error")
            return
        for m in r.get("matches", []):
            if m.get("reservationid") and m.get("server"):
                found[m["reservationid"]] = (m, "recientes")

        # Steam Web API (opcional): códigos de partida nuevos desde el último conocido
        key, auth, last = (db.get_setting(k) for k in ("steam_webapi_key", "steam_auth_code", "steam_last_sharecode"))
        if key and auth and not last:  # sin código de partida inicial: se saca de la más reciente
            last = bootstrap_sharecode([m for m, _ in found.values()], r.get("steamid"))
        if key and auth and last:
            try:
                codes = webapi.new_codes(key, r.get("steamid"), auth, last)
                args = []
                for c in codes:
                    args += list(webapi.decode_sharecode(c))
                for i in range(0, len(args), 3 * 8):  # de 8 en 8 partidas por consulta
                    rr = _gc(["full", *args[i:i + 24]])
                    for m in rr.get("matches", []):
                        if m.get("reservationid") and m.get("server"):
                            found.setdefault(m["reservationid"], (m, "web api"))
                if codes:
                    db.set_setting("steam_last_sharecode", codes[-1])
                db.set_setting("webapi_status", f"ok · {len(codes)} códigos nuevos")
            except Exception as e:
                db.set_setting("webapi_status", f"error: {e}")

        new = 0
        for rid, (info, source) in sorted(found.items(), key=lambda x: x[1][0].get("matchtime") or 0):
            fname = filename(info)
            prev = db.q1("SELECT status FROM auto_demos WHERE reservationid=?", (str(rid),))
            if _have(fname) or (prev and prev["status"] in ("ok", "caducada")):
                continue  # (descargar el archivo es HTTP a los servidores de demos: no toca el GC)
            try:
                _download(info)
                _record(info, "ok", "descargada", source)
                new += 1
            except urllib.error.HTTPError as e:
                # Recién terminada, Valve tarda unos minutos en subir la demo: un 404 entonces es «aún no está»
                fresh = info.get("matchtime") and time.time() - info["matchtime"] < 3 * 3600
                if e.code == 404 and fresh:
                    _record(info, "pendiente", "Valve aún la está preparando", source)
                else:
                    _record(info, "caducada" if e.code == 404 else "error",
                            "Valve ya la borró" if e.code == 404 else f"HTTP {e.code}", source)
            except Exception as e:
                traceback.print_exc()
                _record(info, "error", str(e), source)
            finally:
                status.update(downloading=None, progress=None)
        status["message"] = (f"{new} demo(s) nuevas descargadas" if new else "Todas tus demos recientes ya están") + \
            f" · {len(found)} partidas recientes en Steam"
        if new:
            from . import importer
            time.sleep(importer.STABLE_SECONDS + 1)  # el escáner espera a que el archivo lleve un rato sin cambios
            importer.scan_now()
        removed = prune_demos()
        if removed:
            status["message"] += f" · {len(removed)} demo(s) antiguas borradas (máx. {MAX_DEMOS})"
    except Exception as e:
        traceback.print_exc()
        status["message"] = f"Error: {e}"
    finally:
        status["running"] = False
        _lock.release()


# ---------------------------------------------------------------- Web API: código inicial y cola mientras juegas
CODES_EVERY = 120   # con CS2 abierto se pregunta a la Web API cada 2 minutos por partidas nuevas
queue = {"codes": [], "checked": None, "error": None}   # partidas terminadas cuya demo aún no está en la app


def _my_steamid():
    sid = db.get_setting("gsi_steamid")
    if sid and sid.startswith("7656"):
        return sid
    r = db.q1("SELECT my_steamid FROM matches WHERE my_steamid LIKE '7656%' GROUP BY my_steamid ORDER BY COUNT(*) DESC LIMIT 1")
    return r["my_steamid"] if r else None


def bootstrap_sharecode(matches=None, steamid=None):
    """Calcula el «código de tu última partida» a partir de los datos de su demo (matchid, reserva y los
    16 bits bajos del puerto) y lo guarda si Steam lo acepta. Así la Web API funciona sin pegarlo a mano."""
    key, auth = db.get_setting("steam_webapi_key"), db.get_setting("steam_auth_code")
    steamid = steamid or _my_steamid()
    if not (key and auth and steamid):
        return None
    if not matches:  # sin consultar a Valve: de los .dem.info que ya tenemos
        from . import proto
        matches = []
        for f in UPLOAD_DIR.glob("*.dem.info"):
            try:
                matches.append(proto.match_info(f.read_bytes()))
            except Exception:
                continue
    ok = [m for m in matches if m.get("matchid") and m.get("reservationid") and m.get("tv_port") is not None]
    for m in sorted(ok, key=lambda m: m.get("matchtime") or 0, reverse=True)[:3]:
        code = webapi.encode_sharecode(m["matchid"], m["reservationid"], m["tv_port"] & 0xFFFF)
        try:
            webapi.next_code(key, steamid, auth, code)  # si no es válido, Steam responde 412
        except ValueError:
            continue
        except Exception:
            return None
        db.set_setting("steam_last_sharecode", code)
        db.set_setting("webapi_status", "código inicial calculado automáticamente")
        return code
    return None


def _demo_known(rid):
    return bool(db.q1("SELECT 1 FROM auto_demos WHERE reservationid=? AND status='ok'", (str(rid),))
                or db.q1("SELECT 1 FROM imported_files WHERE status='ok' AND path LIKE ?", (f"%{int(rid):021d}%",)))


def check_queue(notify=True):
    """Partidas que ya terminaron (según la Web API) y cuya demo aún no está. Avisa una vez por partida."""
    key, auth = db.get_setting("steam_webapi_key"), db.get_setting("steam_auth_code")
    last = db.get_setting("steam_last_sharecode") or bootstrap_sharecode()
    steamid = _my_steamid()
    if not (key and auth and last and steamid):
        queue.update(codes=[], error="Configura la Steam Web API en Ajustes para ver la cola mientras juegas")
        return queue
    try:
        codes = webapi.new_codes(key, steamid, auth, last)
    except Exception as e:
        queue.update(error=str(e), checked=datetime.now().isoformat(timespec="seconds"))
        return queue
    pending = [c for c in codes if not _demo_known(webapi.decode_sharecode(c)[1])]
    seen = set(json.loads(db.get_setting("queue_notified") or "[]"))
    fresh = [c for c in pending if c not in seen]
    queue.update(codes=pending, error=None, checked=datetime.now().isoformat(timespec="seconds"))
    if fresh and notify:
        from .utils_extra import notify_async
        n = len(pending)
        notify_async("Partida terminada · CS2 FerniPlayer",
                     (f"Tu partida ya tiene repetición. " if len(fresh) == 1 else f"{len(fresh)} partidas nuevas con repetición. ")
                     + (f"{n} en cola: " if n > 1 else "")
                     + "descárgala en CS2 (Ver → Tus partidas) y la analizo al momento, o se procesará sola al cerrar CS2.")
    db.set_setting("queue_notified", json.dumps(sorted(seen | set(pending))[-60:]))
    return queue


def start_background(interval=600):
    def loop():
        time.sleep(20)
        while True:
            run_once()
            time.sleep(interval)

    def codes_loop():
        """Mientras juegas: la Web API (servicio web de Steam, no toca el juego) dice qué partidas han terminado."""
        time.sleep(30)
        while True:
            try:
                if db.get_setting("autodemo_enabled", "1") == "1" and _running("cs2.exe"):
                    check_queue()
                elif queue["codes"] and not _running("cs2.exe"):
                    # Has cerrado CS2 con partidas en cola: se descargan y analizan ya, una detrás de otra
                    queue["codes"] = []
                    time.sleep(15)  # margen para que Steam suelte la sesión del juego
                    run_once()
            except Exception:
                traceback.print_exc()
            time.sleep(CODES_EVERY)

    threading.Thread(target=loop, daemon=True, name="autodemo").start()
    threading.Thread(target=codes_loop, daemon=True, name="autodemo-codes").start()
