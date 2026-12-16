"""Lineups sacados de demos de profesionales (apartado «Lineups»).

Las demos se dejan en demos\\pro\\ (sueltas o en el .rar/.zip que da HLTV). De cada demo se saca cada
granada lanzada: posición y ángulo del jugador, técnica (clic, salto, movimiento), trayectoria y dónde
cayó. Un lanzamiento que se repite (mismo sitio, mismo ángulo, cae en el mismo punto) es un lineup.

Solo se leen archivos .dem: nada toca CS2.
"""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import db, radar
from .config import PORT, UPLOAD_DIR

PRO_DIR = UPLOAD_DIR / "pro"
PRO_DIR.mkdir(exist_ok=True)
TMP_DIR = PRO_DIR / "_descomprimiendo"
ARCHIVES = (".rar", ".zip", ".7z", ".gz", ".bz2")
STABLE_SECONDS = 20          # espera a que termine la descarga
TICKRATE = 64

WEAPON_KIND = {"weapon_smokegrenade": "smoke", "weapon_flashbang": "flash", "weapon_hegrenade": "he",
               "weapon_molotov": "molotov", "weapon_incgrenade": "molotov"}
PROJ_KIND = {"CSmokeGrenadeProjectile": "smoke", "CFlashbangProjectile": "flash", "CHEGrenadeProjectile": "he",
             "CMolotovProjectile": "molotov"}
KIND_ES = {"smoke": "Humo", "flash": "Flash", "he": "HE", "molotov": "Molotov"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS pro_demos (
    path TEXT PRIMARY KEY, size INTEGER, maps TEXT, status TEXT, message TEXT, throws INTEGER, at TEXT
);
CREATE TABLE IF NOT EXISTS nade_throws (
    id INTEGER PRIMARY KEY AUTOINCREMENT, demo TEXT, map TEXT, kind TEXT, team TEXT,
    steamid TEXT, name TEXT, tick INTEGER,
    sx REAL, sy REAL, sz REAL, pitch REAL, yaw REAL,
    click TEXT, jump INTEGER, move TEXT, crouch INTEGER,
    lx REAL, ly REAL, lz REAL, air REAL, place_from TEXT, traj TEXT
);
CREATE INDEX IF NOT EXISTS ix_nade_throws_map ON nade_throws(map);
CREATE TABLE IF NOT EXISTS nade_places (     -- zona del radar (callout) según dónde estaban los jugadores
    map TEXT, gx INTEGER, gy INTEGER, gz INTEGER, place TEXT, n INTEGER,
    PRIMARY KEY (map, gx, gy, gz, place)
);
CREATE TABLE IF NOT EXISTS nade_favs (key TEXT PRIMARY KEY, at TEXT);
-- Identidad fija de cada lineup (favoritos y capturas van por su key). seed = id del primer lanzamiento
-- del grupo: los lanzamientos se agrupan por orden de id y las demos nuevas tienen ids mayores, así que
-- el grupo de un lineup que ya existía conserva su seed aunque cambie su representante.
-- shot_pos = desde dónde se hizo la captura en CS2 (para saber si se ha quedado desfasada)
CREATE TABLE IF NOT EXISTS nade_ids (
    map TEXT, seed INTEGER, key TEXT, kind TEXT, jump INTEGER, click TEXT,
    sx REAL, sy REAL, sz REAL, pitch REAL, yaw REAL, shot_pos TEXT,
    PRIMARY KEY (map, seed)
);
"""
with db.transaction() as _c:
    _c.executescript(SCHEMA)


def _seed():
    r"""Versión instalada: la primera vez copia los lineups ya procesados que trae (seed\lineups.db),
    para que no haga falta bajar demos de HLTV. Las capturas se leen directamente de seed\lineups\."""
    from .config import SEED_DIR
    src = SEED_DIR / "lineups.db"
    if not src.is_file() or db.q1("SELECT COUNT(*) n FROM nade_throws")["n"]:
        return
    with db.transaction() as c:
        c.execute("ATTACH DATABASE ? AS seed", (str(src),))
        try:
            for t in ("nade_throws", "nade_places", "nade_ids", "pro_demos"):
                c.execute(f"INSERT OR IGNORE INTO {t} SELECT * FROM seed.{t}")
        finally:
            c.commit()
            c.execute("DETACH DATABASE seed")


try:
    _seed()
except Exception as _e:   # noqa: BLE001 — sin lineups de serie la app funciona igual
    print("[lineups] no se pudieron copiar los lineups de serie:", _e)

GRID_XY, GRID_Z = 96, 160

status = {"running": False, "current": None, "done": 0, "total": 0, "last_error": None, "last_run": None}
_lock = threading.Lock()


# ---------------------------------------------------------------- nombres de las zonas
def place_name(p, mp=None):
    """Nombre del callout como lo dicen los jugadores (pestaña Mapas: español o inglés)."""
    from . import callouts
    return callouts.name(mp, p) if p else ""


# ---------------------------------------------------------------- lectura de una demo
def _records(df):
    return df.to_dict("records") if df is not None and len(df) else []


def _land(pts):
    """Índice del punto donde la granada se para (el humo se queda quieto; el resto acaba ahí)."""
    for i in range(1, len(pts) - 6):
        if all(math.dist(pts[i][1:], pts[i + k][1:]) < 2 for k in (2, 4, 6)):
            return i
    return len(pts) - 1


def extract(path):
    """Lee una demo: (mapa, lista de lanzamientos, contador de zonas por casilla)."""
    from .demoparse import DemoParser
    p = DemoParser(str(path))
    mp = (p.parse_header() or {}).get("map_name") or ""

    # Empieza en el último «match start» (los pros reinician antes de jugar); si no hay, en la 1.ª ronda
    start = 0
    for ev in ("round_announce_match_start", "round_freeze_end"):
        try:
            rows = _records(p.parse_event(ev))
        except Exception:
            rows = []
        if rows:
            start = max(r["tick"] for r in rows) if ev == "round_announce_match_start" else min(r["tick"] for r in rows)
            break

    fire = p.parse_event("weapon_fire", player=["X", "Y", "Z", "pitch", "yaw", "velocity_X", "velocity_Y",
                                                  "velocity_Z", "last_place_name", "team_num", "ducking"])
    fire = [r for r in _records(fire) if r.get("weapon") in WEAPON_KIND and r["tick"] >= start]

    g = p.parse_grenades()
    g = g.where([gt in PROJ_KIND and x is not None and x == x for gt, x in zip(g["grenade_type"], g["x"])])
    projs = defaultdict(list)          # (steamid, kind) -> [(primer tick, puntos)]
    for (eid, gtype), grp in g.groups(["grenade_entity_id", "grenade_type"], "tick"):
        # El mismo id de entidad se reutiliza: se parte donde hay un salto de ticks
        pts, last = [], None
        for t, x, y, z, sid in zip(grp["tick"], grp["x"], grp["y"], grp["z"], grp["steamid"]):
            if last is not None and t - last > 8 and pts:
                projs[(str(pts[0][4]), PROJ_KIND[gtype])].append((pts[0][0], [q[:4] for q in pts]))
                pts = []
            pts.append((int(t), float(x), float(y), float(z), sid))
            last = t
        if pts:
            projs[(str(pts[0][4]), PROJ_KIND[gtype])].append((pts[0][0], [q[:4] for q in pts]))

    throws, used = [], set()
    for f in fire:
        kind = WEAPON_KIND[f["weapon"]]
        sid = str(f.get("user_steamid"))
        best = None
        for i, (t0, pts) in enumerate(projs.get((sid, kind), [])):
            if (sid, kind, i) not in used and f["tick"] <= t0 <= f["tick"] + 32 and (best is None or t0 < best[1]):
                best = (i, t0, pts)
        if not best or len(best[2]) < 3:
            continue
        used.add((sid, kind, best[0]))
        pts = best[2]
        li = _land(pts)
        land = pts[li]
        sx, sy, sz = f["user_X"], f["user_Y"], f["user_Z"]
        if math.hypot(land[1] - sx, land[2] - sy) < 200:      # tirada a los pies: no es un lineup
            continue
        vx, vy, vz = f.get("user_velocity_X") or 0, f.get("user_velocity_Y") or 0, f.get("user_velocity_Z") or 0
        # Fuerza del lanzamiento: velocidad inicial de la granada menos la que le da el jugador (x1,25).
        # CS2: clic izquierdo ~675, los dos ~439, derecho ~203 unidades/s
        a, b = pts[0], pts[min(2, len(pts) - 1)]
        dt = (b[0] - a[0]) / TICKRATE or 1 / TICKRATE
        tv = [(b[k] - a[k]) / dt - 1.25 * v for k, v in ((1, vx), (2, vy), (3, vz))]
        speed = math.sqrt(sum(c * c for c in tv))
        click = "L" if speed > 560 else "LR" if speed > 320 else "R"
        h = math.hypot(vx, vy)
        move = "quieto" if h < 10 else "andando" if h <= 140 else "corriendo"
        step = max(1, li // 40)
        traj = [[round(q[1]), round(q[2]), round(q[3])] for q in pts[:li + 1:step]]
        if traj[-1] != [round(land[1]), round(land[2]), round(land[3])]:
            traj.append([round(land[1]), round(land[2]), round(land[3])])
        throws.append({
            "kind": kind, "team": {2: "T", 3: "CT"}.get(f.get("user_team_num"), ""), "steamid": sid,
            "name": f.get("user_name") or "", "tick": int(f["tick"]),
            "sx": sx, "sy": sy, "sz": sz, "pitch": f["user_pitch"], "yaw": f["user_yaw"],
            "click": click, "jump": int(vz > 60), "move": move, "crouch": int(bool(f.get("user_ducking"))),
            "lx": land[1], "ly": land[2], "lz": land[3], "air": round((land[0] - pts[0][0]) / TICKRATE, 2),
            "place_from": f.get("user_last_place_name") or "", "traj": json.dumps(traj, separators=(",", ":")),
        })

    # Zonas del radar: dónde estaba cada jugador (cada segundo) y cómo se llamaba esa zona
    cells = Counter()
    last_tick = int(max(g["tick"])) if len(g) else start
    if last_tick > start:
        try:
            df = p.parse_ticks(["X", "Y", "Z", "last_place_name"], ticks=list(range(start, last_tick, TICKRATE)))
            for x, y, z, pl in zip(df["X"], df["Y"], df["Z"], df["last_place_name"]):
                if pl and x == x:
                    cells[(int(x // GRID_XY), int(y // GRID_XY), int(z // GRID_Z), pl)] += 1
        except Exception:
            pass
    return mp, throws, cells


def _same_demo(c, mp, throws, demo_key):
    """¿Ya está guardada esta demo con otro nombre? (el mismo .rar descargado dos veces: «… (1).rar»). Misma
    demo = mismo mapa y los mismos lanzamientos (cuántos, el primero y el último). Devuelve con qué nombre."""
    if not throws:
        return None
    ticks = [t["tick"] for t in throws]
    for r in c.execute("""SELECT demo, COUNT(*), MIN(tick), MAX(tick) FROM nade_throws WHERE map=? AND demo<>?
                          GROUP BY demo""", (mp, demo_key)).fetchall():
        if r[1] == len(throws) and r[2] == min(ticks) and r[3] == max(ticks):
            return r[0]
    return None


def _save(demo_key, mp, throws, cells):
    """Guarda los lanzamientos de una demo. Si ya estaba con otro nombre no la repite (cada lanzamiento repetido
    parecería un lineup) y devuelve con qué nombre estaba."""
    with db.transaction() as c:
        c.execute("DELETE FROM nade_throws WHERE demo=?", (demo_key,))
        dup = _same_demo(c, mp, throws, demo_key)
        if not dup:
            c.executemany(f"""INSERT INTO nade_throws (demo, map, {', '.join(throws[0])}) VALUES (?, ?, {', '.join('?' * len(throws[0]))})""",
                          [(demo_key, mp, *t.values()) for t in throws]) if throws else None
            c.executemany("""INSERT INTO nade_places (map, gx, gy, gz, place, n) VALUES (?, ?, ?, ?, ?, ?)
                             ON CONFLICT(map, gx, gy, gz, place) DO UPDATE SET n = n + excluded.n""",
                          [(mp, *k, n) for k, n in cells.items()])
    _cache.clear()
    return dup


_dupes_checked = False


def drop_dupes():
    """Quita las demos guardadas dos veces antes de que existiera _same_demo (se queda la primera). Devuelve
    cuántas quitó."""
    rows = db.q("""SELECT demo, map, COUNT(*) n, MIN(tick) t0, MAX(tick) t1, MIN(id) first FROM nade_throws
                   GROUP BY demo ORDER BY first""")
    # Se queda la del nombre original («partida.rar» antes que «partida (1).rar»)
    rows.sort(key=lambda r: (bool(re.search(r" \(\d+\)\.\w+$", r["demo"].split("|")[0])), r["first"]))
    keep, drop = {}, {}
    for r in rows:
        k = (r["map"], r["n"], r["t0"], r["t1"])
        if k in keep:
            drop[r["demo"]] = keep[k]
        else:
            keep[k] = r["demo"]
    if not drop:
        return 0
    with db.transaction() as c:
        c.executemany("DELETE FROM nade_throws WHERE demo=?", [(d,) for d in drop])
        for f in {d.split("|")[0] for d in drop}:
            left = c.execute("SELECT COUNT(*) FROM nade_throws WHERE demo=? OR demo LIKE ?", (f, f + "|%")).fetchone()[0]
            if not left:
                orig = next(o for d, o in drop.items() if d.split("|")[0] == f).split("|")[0]
                c.execute("UPDATE pro_demos SET throws=0, message=? WHERE path=?",
                          (f"Repetida: ya estaba en {Path(orig).name}", f))
    _cache.clear()
    return len(drop)


# ---------------------------------------------------------------- carpeta demos\pro
def _tar():
    p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
    return str(p) if p.exists() else "tar"


def pending():
    seen = {r["path"]: r["size"] for r in db.q("SELECT path, size FROM pro_demos")}
    out = []
    for f in PRO_DIR.iterdir():
        if not f.is_file():
            continue
        n = f.name.lower()
        if not (n.endswith(".dem") or n.endswith(ARCHIVES)):
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        if time.time() - st.st_mtime < STABLE_SECONDS:
            continue
        if seen.get(str(f)) != st.st_size:
            out.append(f)
    return sorted(out, key=lambda f: f.stat().st_mtime)


def process_file(f):
    """Procesa un .dem o un archivo con varias demos. Devuelve (mapas, lanzamientos)."""
    f = Path(f)
    maps, total = [], 0
    if f.name.lower().endswith(".dem"):
        dems, tmp = [f], None
    else:
        tmp = TMP_DIR / re.sub(r"[^\w.-]", "_", f.stem)
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        r = subprocess.run([_tar(), "-xf", str(f), "-C", str(tmp)], capture_output=True, text=True,
                           creationflags=0x08000000, timeout=1800)
        if r.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError("No se pudo descomprimir: " + (r.stderr or "").strip()[:200])
        dems = sorted(tmp.rglob("*.dem"))
        if not dems:
            shutil.rmtree(tmp, ignore_errors=True)
            raise RuntimeError("El archivo no tiene demos (.dem)")
    dups = []
    try:
        for i, d in enumerate(dems):
            status["current"] = f.name + (f" · demo {i + 1} de {len(dems)}" if len(dems) > 1 else "")
            mp, throws, cells = extract(d)
            dup = _save(f"{f}|{d.name}", mp, throws, cells)
            maps.append(mp)
            if dup:
                dups.append(Path(dup.split("|")[0]).name)
            else:
                total += len(throws)
            try:   # rasgos de estilo de los 10 jugadores (Análisis → Estilo de juego), una vez por demo
                from . import estilo, heat
                key = f"{Path(dup.split('|')[0]).name}|{dup.split('|')[-1]}" if dup else f"{f.name}|{d.name}"
                if not estilo.has(key):
                    estilo.save_pro(key, heat.analyze(str(d), mp), mp, d)
            except Exception as e:
                print("[estilo]", d.name, e)
            if not dup:
                try:   # la mira de cada profesional (Binds → Miras)
                    from . import miras
                    miras.save_pro(d, mp, f"{f.name}|{d.name}")
                except Exception as e:
                    print("[miras pro]", d.name, e)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return maps, total, dups


def run_once():
    global _dupes_checked
    if not _lock.acquire(blocking=False):
        return
    try:
        if not _dupes_checked:
            _dupes_checked = True
            try:
                n = drop_dupes()
                if n:
                    print(f"[lineups] {n} demos pro repetidas quitadas (cada lanzamiento repetido parecía un lineup)")
            except Exception as e:
                print("[lineups] repetidas:", e)
        files = pending()
        status.update(running=bool(files), done=0, total=len(files), last_error=None)
        for f in files:
            size = f.stat().st_size
            try:
                maps, n, dups = process_file(f)
                row = {"status": "ok", "message": f"Repetida: ya estaba en {dups[0]}" if dups and not n else "",
                       "maps": ",".join(maps), "throws": n}
            except Exception as e:
                row = {"status": "error", "message": str(e)[:300], "maps": "", "throws": 0}
                status["last_error"] = f"{f.name}: {e}"
            db.insert("pro_demos", {"path": str(f), "size": size, **row,
                                    "at": datetime.now().isoformat(timespec="seconds")}, replace=True)
            status["done"] += 1
    finally:
        status.update(running=False, current=None, last_run=datetime.now().isoformat(timespec="seconds"))
        _lock.release()


def start_background():
    """Revisa demos\\pro cada 30 s (solo la app principal; la copia de pruebas lo hace al pulsar el botón)."""
    if PORT != 3030:
        return

    def loop():
        while True:
            try:
                run_once()
            except Exception as e:
                status["last_error"] = str(e)
            time.sleep(30)
    threading.Thread(target=loop, daemon=True, name="lineups").start()


def forget(path):
    """Quita una demo (y sus lanzamientos) de los lineups."""
    with db.transaction() as c:
        c.execute("DELETE FROM nade_throws WHERE demo=? OR demo LIKE ?", (path, path + "|%"))
        c.execute("DELETE FROM pro_demos WHERE path=?", (path,))
    _cache.clear()


# ---------------------------------------------------------------- agrupar en lineups
_cache = {}


def _places(mp):
    grid = defaultdict(Counter)
    for r in db.q("SELECT gx, gy, gz, place, n FROM nade_places WHERE map=?", (mp,)):
        grid[(r["gx"], r["gy"], r["gz"])][r["place"]] += r["n"]
    return grid


def _place_at(grid, x, y, z):
    gx, gy, gz = int(x // GRID_XY), int(y // GRID_XY), int(z // GRID_Z)
    for rad in (0, 1, 2):
        tot = Counter()
        for dx in range(-rad, rad + 1):
            for dy in range(-rad, rad + 1):
                for dz in (0, -1, 1):
                    tot.update(grid.get((gx + dx, gy + dy, gz + dz), {}))
        if tot:
            return tot.most_common(1)[0][0]
    # Flashes que explotan en el aire o sitios donde nadie pisa: la zona más cercana en el plano
    for rad in (1, 2, 3, 4):
        tot = Counter()
        for (cx, cy, _cz), c in grid.items():
            if abs(cx - gx) <= rad and abs(cy - gy) <= rad:
                tot.update(c)
        if tot:
            return tot.most_common(1)[0][0]
    return ""


def _adiff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def _same(t, r):
    """Mismo lanzamiento: mismo sitio y mismo ángulo (dónde cae se mira después: a veces rebota)."""
    return (math.hypot(t["sx"] - r["sx"], t["sy"] - r["sy"]) < 40 and abs(t["sz"] - r["sz"]) < 48
            and _adiff(t["yaw"], r["yaw"]) < 2.5 and abs(t["pitch"] - r["pitch"]) < 2.5)


def _near_land(t, r):
    return math.hypot(t["lx"] - r["lx"], t["ly"] - r["ly"]) < 150 and abs(t["lz"] - r["lz"]) < 120


def _main_landing(g):
    """De un mismo lanzamiento, los que caen en el sitio más repetido (el resto rebotó o chocó con algo)."""
    subs = []
    for t in g:
        for s in subs:
            if _near_land(t, s[0]):
                s.append(t)
                break
        else:
            subs.append([t])
    return max(subs, key=len)


def fav_key(mp, r):
    return f"{mp}|{r['kind']}|{round(r['sx'] / 24)}|{round(r['sy'] / 24)}|{round(r['yaw'])}|{round(r['pitch'])}|{r['jump']}{r['click']}"


def clusters(mp):
    """Lanzamientos parecidos agrupados. Cada grupo es un lineup si se ha visto 2 veces o más."""
    rows = db.q("""SELECT id, kind, team, steamid, name, sx, sy, sz, pitch, yaw, click, jump, move, crouch,
                          lx, ly, lz, air, place_from, traj, demo FROM nade_throws WHERE map=? ORDER BY id""", (mp,))
    groups, index = [], defaultdict(list)          # índice por casilla de 64 u del origen
    for t in rows:
        sig = (t["kind"], t["click"], t["jump"], t["move"], t["crouch"])
        cx, cy = int(t["sx"] // 64), int(t["sy"] // 64)
        hit = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for gi in index.get((cx + dx, cy + dy, sig), ()):
                    if _same(t, groups[gi][0]):
                        hit = gi
                        break
                if hit is not None:
                    break
            if hit is not None:
                break
        if hit is None:
            groups.append([t])
            index[(cx, cy, sig)].append(len(groups) - 1)
        else:
            groups[hit].append(t)
    return [g for g in groups if len(g) >= 2]


_ids_lock = threading.Lock()


def _assign_keys(mp, out):
    """Pone a cada lineup su key fija (ver tabla nade_ids).

    1. Grupo ya conocido (mismo seed) → la key de siempre, aunque el representante se haya movido.
    2. Si no, un lineup conocido que se ha quedado sin grupo (p. ej. se quitó la demo de su primer
       lanzamiento) y es el mismo lanzamiento (mismo tipo, técnica, sitio y ángulo) → hereda su key.
    3. Si no, es nuevo: key = fav_key del representante (la de antes de esta tabla, así las capturas
       y favoritos que ya había se conservan la primera vez)."""
    with _ids_lock, db.transaction() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM nade_ids WHERE map=?", (mp,)).fetchall()]
        by_seed = {r["seed"]: r for r in rows}
        used = set()
        for l in out:
            r = by_seed.get(l["_seed"])
            if r:
                l["key"] = r["key"]
                used.add(r["key"])
        orphans = [r for r in rows if r["key"] not in used]
        taken = {r["key"] for r in rows}
        for l in out:
            if l["key"]:
                continue
            rep = l["_rep"]
            cands = [r for r in orphans if r["kind"] == rep["kind"] and r["jump"] == rep["jump"]
                     and r["click"] == rep["click"] and _same(rep, r)]
            if cands:
                r = min(cands, key=lambda r: math.hypot(r["sx"] - rep["sx"], r["sy"] - rep["sy"])
                        + 20 * (_adiff(r["yaw"], rep["yaw"]) + abs(r["pitch"] - rep["pitch"])))
                orphans.remove(r)
                c.execute("UPDATE nade_ids SET seed=? WHERE map=? AND seed=?", (l["_seed"], mp, r["seed"]))
                l["key"] = r["key"]
                continue
            k = fav_key(mp, rep)
            if k in taken:
                k += f"|{l['_seed']}"
            taken.add(k)
            l["key"] = k
            c.execute("""INSERT OR REPLACE INTO nade_ids (map, seed, key, kind, jump, click, sx, sy, sz, pitch, yaw)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (mp, l["_seed"], k, rep["kind"], rep["jump"], rep["click"],
                       rep["sx"], rep["sy"], rep["sz"], rep["pitch"], rep["yaw"]))


def _moved(a, b):
    """¿La captura (hecha desde a) ya no vale para el lineup (ahora en b)? pos = [x, y, z, pitch, yaw]."""
    return (math.hypot(a[0] - b[0], a[1] - b[1]) > 12 or abs(a[2] - b[2]) > 24
            or abs(a[3] - b[3]) > 0.6 or _adiff(a[4], b[4]) > 0.6)


def mark_shot(mp, key, pos):
    """Lo llama lineshots al guardar una captura."""
    db.ex("UPDATE nade_ids SET shot_pos=? WHERE map=? AND key=?", (json.dumps(pos), mp, key))


def lineups(mp):
    ver = db.q1("SELECT COUNT(*) n, MAX(id) m FROM nade_throws WHERE map=?", (mp,))
    favs = {r["key"] for r in db.q("SELECT key FROM nade_favs")}
    from . import callouts
    key = (mp, ver["n"], ver["m"], callouts.lang_pref())
    if key not in _cache:
        _cache[key] = _build(mp)
    out = dict(_cache[key])
    from . import lineshots
    have = lineshots.existing(mp)
    spos = {r["key"]: r["shot_pos"] for r in db.q("SELECT key, shot_pos FROM nade_ids WHERE map=?", (mp,))}
    res = []
    for l in out["lineups"]:
        sid = lineshots.shot_id(l["key"])
        shot = sid in have
        old = False
        if shot:
            if spos.get(l["key"]):
                old = _moved(json.loads(spos[l["key"]]), l["pos"])
            else:   # capturas de antes de guardar desde dónde se hicieron: se hicieron desde aquí
                mark_shot(mp, l["key"], l["pos"])
        res.append(dict(l, fav=l["key"] in favs, sid=sid, shot=shot, shot_old=old))
    out["lineups"] = res
    out["shots"] = sum(l["shot"] and not l["shot_old"] for l in res)
    out["todo"] = len(res) - out["shots"]
    # capturas que se descargan por mapa (release «lineups» del repositorio)
    from . import lineupspack
    try:
        out["pack"] = lineupspack.ensure(mp, sum(not l["shot"] for l in res))
    except Exception as e:  # noqa: BLE001
        out["pack"] = {"state": "error", "error": str(e)}
    return out


def _build(mp):
    ov = radar.overview(mp)
    if not ov:
        return {"map": mp, "error": "No encuentro el radar de este mapa en tu CS2", "lineups": [], "targets": []}
    lower_z = ov.get("lower_max_z")
    grid = _places(mp)
    px = lambda x, y: [round(v, 1) for v in radar.to_pixel(ov, x, y)]
    out = []
    for allg in clusters(mp):
        g = _main_landing(allg)
        if len(g) < 2:
            continue
        # Representante: el lanzamiento más cercano a la media (origen y ángulo)
        mx = sum(t["sx"] for t in g) / len(g)
        my = sum(t["sy"] for t in g) / len(g)
        rep = min(g, key=lambda t: math.hypot(t["sx"] - mx, t["sy"] - my)
                  + 20 * sum(_adiff(t["yaw"], u["yaw"]) + abs(t["pitch"] - u["pitch"]) for u in g) / len(g))
        dev = max(max(_adiff(t["yaw"], rep["yaw"]), abs(t["pitch"] - rep["pitch"])) for t in g)
        precision = None if len(g) < 3 else "Holgada" if dev > 1.5 else "Precisa" if dev > 0.6 else "Muy precisa"
        teams = Counter(t["team"] for t in g if t["team"])
        players = len({t["steamid"] for t in g})
        frm = place_name(Counter(t["place_from"] for t in g if t["place_from"]).most_common(1)[0][0]
                         if any(t["place_from"] for t in g) else _place_at(grid, rep["sx"], rep["sy"], rep["sz"]), mp)
        to = place_name(_place_at(grid, rep["lx"], rep["ly"], rep["lz"]), mp)
        name = f"{KIND_ES[rep['kind']]} a {to or 'zona sin nombre'}" + (f" desde {frm}" if frm and frm != to else "")
        traj = json.loads(rep["traj"])
        airs = sorted(t["air"] for t in g)
        out.append({
            "key": None, "_seed": allg[0]["id"], "_rep": rep, "kind": rep["kind"], "team": teams.most_common(1)[0][0] if teams else "",
            "name": name, "from": frm, "to": to,
            "click": rep["click"], "jump": bool(rep["jump"]), "move": rep["move"], "crouch": bool(rep["crouch"]),
            "precision": precision, "air": airs[len(airs) // 2], "n": len(g), "total": len(allg), "players": players,
            "demos": len({t["demo"] for t in g}),
            "names": [n for n, _ in Counter(t["name"] for t in g).most_common(3)],
            "start": px(rep["sx"], rep["sy"]), "land": px(rep["lx"], rep["ly"]),
            "lower": bool(lower_z is not None and rep["sz"] < lower_z),
            "land_lower": bool(lower_z is not None and rep["lz"] < lower_z),
            "traj": [px(q[0], q[1]) for q in traj],
            "console": f"setpos {rep['sx']:.2f} {rep['sy']:.2f} {rep['sz']:.2f};setang {rep['pitch']:.2f} {rep['yaw']:.2f} 0",
            "pos": [round(rep["sx"], 2), round(rep["sy"], 2), round(rep["sz"], 2),
                    round(rep["pitch"], 2), round(rep["yaw"], 2)],
            "_l": (rep["lx"], rep["ly"], rep["lz"]),
        })
    # Recomendados: los que más se repiten entre jugadores distintos (el 25 % de arriba, mínimo 3 veces)
    if out:
        cut = sorted((l["n"] for l in out), reverse=True)[max(0, len(out) // 4 - 1)]
        for l in out:
            l["rec"] = l["n"] >= max(3, cut) and l["players"] >= 2
    out.sort(key=lambda l: (-l["n"], l["name"]))
    # Destinos: lineups del mismo tipo que caen en el mismo sitio (en el radar es un solo punto)
    targets = []
    for i, l in enumerate(out):
        l["id"] = i
        for tg in targets:
            if tg["kind"] == l["kind"] and math.dist(tg["_l"][:2], l["_l"][:2]) < 160 and abs(tg["_l"][2] - l["_l"][2]) < 150:
                tg["lineups"].append(i)
                l["target"] = tg["id"]
                break
        else:
            l["target"] = len(targets)
            targets.append({"id": len(targets), "kind": l["kind"], "x": l["land"][0], "y": l["land"][1],
                            "lower": l["land_lower"], "place": l["to"], "lineups": [i], "_l": l["_l"]})
    _assign_keys(mp, out)
    for l in out:
        del l["_l"], l["_seed"], l["_rep"]
    for tg in targets:
        del tg["_l"]
    layers = [""] + (["lower"] if lower_z is not None and radar.radar_png(mp, "lower") else [])
    return {"map": mp, "scale": ov["scale"], "layers": layers, "lineups": out, "targets": targets,
            "throws": db.q1("SELECT COUNT(*) n FROM nade_throws WHERE map=?", (mp,))["n"]}


def summary():
    maps = db.q("""SELECT map, COUNT(*) throws, COUNT(DISTINCT substr(demo, 1, instr(demo || '|', '|') - 1)) demos
                   FROM nade_throws GROUP BY map ORDER BY throws DESC""")
    for m in maps:
        d = lineups(m["map"])
        m["lineups"] = len(d["lineups"])
        m["shots_todo"] = d.get("todo", 0)
    files = db.q("SELECT path, maps, status, message, throws, at FROM pro_demos ORDER BY at DESC")
    for f in files:
        f["name"] = Path(f["path"]).name
    return {"maps": maps, "files": files, "folder": str(PRO_DIR), "status": status,
            "pending": len(pending()), "auto": PORT == 3030}


def set_fav(key, on):
    if on:
        db.insert("nade_favs", {"key": key, "at": datetime.now().isoformat(timespec="seconds")}, replace=True)
    else:
        db.ex("DELETE FROM nade_favs WHERE key=?", (key,))
