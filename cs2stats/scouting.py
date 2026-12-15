"""Scouting para el veto: qué mapas banear y elegir según los mapas de cada jugador.

Medido el 15-12-2026 con 418 jugadores de tus partidas de FACEIT (4.112 pares jugador-mapa, estadísticas de
por vida de FACEIT, mapas con 5 o más partidas):
- Lo que el % de victorias de un mismo jugador cambia de verdad de un mapa a otro es poco: ~3 puntos
  (varianza real 0,0009 tras quitar el azar; con muchas partidas, 0,0004–0,0008).
- Lo que más juega sí dice algo: en los mapas que casi no juega (<5 % de sus partidas) gana 2,5 puntos
  menos que en su media; en sus favoritos (>35 %), 2,2 más. Pendiente lineal 0,106 ± 0,011.
Con eso, para cada jugador y mapa: se parte de lo que dice su cuota de partidas en ese mapa (SHARE_DEV) y se
corrige con su % de victorias allí según cuántas partidas tenga (contracción empírica de Bayes, TAU2). El
equipo es la media de sus jugadores, y el mapa vale lo que tu equipo menos el rival.

Cuándo se sabe quién es el rival:
- FACEIT: en la sala, antes del veto. La partida en curso sale de la web de FACEIT (groupByState, lo mismo que
  usan las extensiones) y la plantilla de la API de datos con tu clave.
- Premier: no. Steam apunta a los demás jugadores 1–4 s antes de que cargue el mapa, ya acabado el veto
  (medido en 16 partidas). Para Premier hay un plan con tu grupo y, al cargar el mapa, el historial de cada
  jugador en ese mapa (tarjeta Jugadores).

Fuentes de los mapas de cada jugador (la primera con 10 o más partidas): FACEIT, Leetify (con clave) o las
partidas tuyas con demo en las que salió; para FACEIT se prefiere FACEIT y para Premier, Leetify.
"""
import json
import math
import threading
import time
import traceback
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import db

TAU2 = 0.0009
# Cuota de partidas en el mapa → diferencia media con su % de victorias general (centro de cada tramo medido)
SHARE_DEV = ((0.025, -0.025), (0.075, -0.016), (0.15, -0.002), (0.275, 0.006), (0.45, 0.022))
TTL = 24 * 3600
MIN_N = 10
SURE = 0.8
LIVE_URL = "https://www.faceit.com/api/match/v1/matches/groupByState?userId={}"
_lock = threading.Lock()
_tables = []
_live = {"t": 0.0, "data": None, "notified": set()}


def _ensure():
    if _tables:
        return
    db.ex("CREATE TABLE IF NOT EXISTS scout_cache (key TEXT PRIMARY KEY, data TEXT, fetched_at REAL)")
    _tables.append(1)


def _cached(key, fetch, ttl=TTL):
    _ensure()
    r = db.q_all("SELECT data, fetched_at FROM scout_cache WHERE key=?", (key,))
    if r and time.time() - r[0]["fetched_at"] < ttl:
        try:
            return json.loads(r[0]["data"])
        except ValueError:
            pass
    try:
        d = fetch()
    except Exception:
        traceback.print_exc()
        return json.loads(r[0]["data"]) if r else None
    if d is not None:
        db.ex("INSERT OR REPLACE INTO scout_cache (key, data, fetched_at) VALUES (?,?,?)",
              (key, json.dumps(d, separators=(",", ":")), time.time()))
    return d


def norm_map(m):
    m = (m or "").strip().lower().replace(" ", "")
    return m if m.startswith(("de_", "cs_", "ar_")) else ("de_" + m if m else None)


# ---------------------------------------------------------------- mapas de un jugador
def _rec(maps, source):
    maps = {k: v for k, v in maps.items() if k and v["n"]}
    n = sum(v["n"] for v in maps.values())
    if not n:
        return None
    return {"source": source, "n": n, "wins": sum(v["w"] for v in maps.values()), "maps": maps}


def from_faceit(pid=None, sid=None):
    """Estadísticas de por vida en FACEIT (5v5) por mapa."""
    from . import faceit
    if not faceit.api_key():
        return None
    def fetch():
        p = pid
        if not p and sid:
            pl = faceit._get("/players", {"game": "cs2", "game_player_id": sid})
            p = (pl or {}).get("player_id")
        if not p:
            return {"none": True}
        st = faceit._get(f"/players/{p}/stats/cs2") or {}
        maps = {}
        for s in st.get("segments") or []:
            if (s.get("type") or "").lower() != "map" or (s.get("mode") or "").lower() != "5v5":
                continue
            ss = s.get("stats") or {}
            try:
                n, w = int(ss.get("Matches") or 0), int(ss.get("Wins") or 0)
            except ValueError:
                continue
            maps[norm_map(s.get("label"))] = {"n": n, "w": w}
        return _rec(maps, "faceit") or {"none": True}
    d = _cached(f"faceit:{pid or sid}", fetch)
    return None if not d or d.get("none") else d


def from_leetify(sid):
    """Últimas 100 partidas del perfil de Leetify (recent_matches: mapa, resultado y origen).
    «matchmaking» es Premier y «matchmaking_competitive», competitivo; las de wingman no cuentan."""
    from . import leetify
    if not sid or not leetify.key():
        return None
    def fetch():
        d = leetify.profile(sid)
        if d.get("_missing"):
            return {"none": True}
        if d.get("_error") or d.get("_nokey"):
            return None                       # fallo de red o sin clave: no se guarda
        maps = defaultdict(lambda: {"n": 0, "w": 0})
        for m in d.get("recent_matches") or []:
            mp = norm_map(m.get("map_name"))
            out = str(m.get("outcome") or "").lower()
            if not mp or "wingman" in str(m.get("data_source") or "") or out not in ("win", "loss", "tie"):
                continue
            maps[mp]["n"] += 1
            maps[mp]["w"] += out == "win"
        return _rec(dict(maps), "leetify") or {"none": True}
    d = _cached(f"leetify2:{sid}", fetch)
    return None if not d or d.get("none") else d


def from_demos(sid):
    """Tus partidas con demo en las que salió (el resultado, visto desde su equipo)."""
    maps = defaultdict(lambda: {"n": 0, "w": 0})
    for r in db.q_all("""SELECT m.map, m.result, mp.my_team FROM match_players mp JOIN matches m ON m.id = mp.match_id
                         WHERE mp.steamid=? AND m.result IN ('W','L','T')""", (str(sid),)):
        won = r["result"] == "W" if r["my_team"] else r["result"] == "L"
        mp = norm_map(r["map"])
        maps[mp]["n"] += 1
        maps[mp]["w"] += won
    return _rec(dict(maps), "demos")


def from_me(mode=None):
    """Tus partidas (todas las fuentes de la app) por mapa, en ese modo si hay bastantes."""
    from .analysis import MODES_5V5
    rows = db.q(f"""SELECT map, result, mode FROM matches WHERE status='finished' AND result IN ('W','L','T')
                    AND mode IN ({','.join('?' * len(MODES_5V5))})""", list(MODES_5V5))
    sel = [r for r in rows if r["mode"] == mode] if mode else rows
    if len(sel) < 30:
        sel = rows
    maps = defaultdict(lambda: {"n": 0, "w": 0})
    for r in sel:
        mp = norm_map(r["map"])
        maps[mp]["n"] += 1
        maps[mp]["w"] += r["result"] == "W"
    rec = _rec(dict(maps), "tus partidas")
    if rec:
        rec["mode"] = mode if sel is not rows or not mode else None
    return rec


def player(sid=None, faceit_pid=None, prefer="leetify"):
    order = (("faceit", "leetify") if prefer == "faceit" else ("leetify", "faceit")) + ("demos",)
    best = None
    for src in order:
        try:
            r = (from_faceit(faceit_pid, sid) if src == "faceit" else from_leetify(sid) if src == "leetify"
                 else from_demos(sid) if sid else None)
        except Exception:
            traceback.print_exc()
            r = None
        if r and r["n"] >= MIN_N:
            return r
        if r and (not best or r["n"] > best["n"]):
            best = r
    return best


# ---------------------------------------------------------------- fórmula
def _share_prior(share):
    pts = SHARE_DEV
    if share <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if share <= x1:
            return y0 + (y1 - y0) * (share - x0) / (x1 - x0)
    return pts[-1][1]


def edges(rec, pool):
    """{mapa: (ventaja en tanto por uno sobre su media, varianza)} de un jugador en los mapas del pool."""
    if not rec:
        return {m: (0.0, TAU2 + 0.0002) for m in pool}
    N, p = rec["n"], rec["wins"] / rec["n"] if rec["n"] else 0.5
    p = min(0.95, max(0.05, p))
    in_pool = sum(rec["maps"].get(m, {}).get("n", 0) for m in pool) or N
    out = {}
    for m in pool:
        x = rec["maps"].get(m) or {"n": 0, "w": 0}
        # La cuota solo dice algo con bastantes partidas (con 1 partida, el 100 % en un mapa no significa nada)
        prior = _share_prior(x["n"] / in_pool) * N / (N + 20)
        if not x["n"]:
            out[m] = (prior, TAU2)
            continue
        v = p * (1 - p) / x["n"]
        b = TAU2 / (TAU2 + v)
        out[m] = (prior + b * (x["w"] / x["n"] - p - prior), TAU2 * v / (TAU2 + v))
    return out


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def team(recs, pool):
    """Media de los jugadores: {mapa: (ventaja, varianza)}."""
    if not recs:
        return {m: (0.0, 0.0) for m in pool}
    es = [edges(r, pool) for r in recs]
    k = len(es)
    return {m: (sum(e[m][0] for e in es) / k, sum(e[m][1] for e in es) / k / k) for m in pool}


def veto(mine, rivals, pool):
    """Mapas ordenados de mejor a peor para tu equipo, con la seguridad de que estén por encima/debajo de la media."""
    a, b = team(mine, pool), team(rivals, pool)
    rows = []
    for m in pool:
        d, var = a[m][0] - b[m][0], a[m][1] + b[m][1]
        rows.append({"map": m, "edge": d, "var": var, "mine": a[m][0], "rival": b[m][0]})
    mean = sum(r["edge"] for r in rows) / len(rows) if rows else 0
    for r in rows:
        sd = math.sqrt(r["var"] * (1 - 1 / len(rows))) if r["var"] else 0
        r["p_better"] = round(100 * _phi((r["edge"] - mean) / sd)) if sd > 1e-9 else 50
        r["rel"] = round(100 * (r["edge"] - mean), 1)          # puntos de % de victorias frente a la media del pool
        r["edge"] = round(100 * r["edge"], 1)
        r["mine"] = round(100 * r["mine"], 1)
        r["rival"] = round(100 * r["rival"], 1)
        del r["var"]
    rows.sort(key=lambda r: -r["rel"])
    for i, r in enumerate(rows):
        r["advice"] = ("elegir" if r["p_better"] >= 100 * SURE else "banear" if r["p_better"] <= 100 * (1 - SURE)
                       else "mejor" if i == 0 else "peor" if i == len(rows) - 1 else None)
    return rows


def _who(name, rec, m, pool):
    """Texto corto de por qué un jugador pesa en ese mapa."""
    if not rec:
        return None
    x = rec["maps"].get(m) or {"n": 0, "w": 0}
    in_pool = sum(rec["maps"].get(k, {}).get("n", 0) for k in pool) or rec["n"]
    return {"name": name, "n": x["n"], "share": round(100 * x["n"] / in_pool), "wr": round(100 * x["w"] / x["n"]) if x["n"] else None,
            "src": rec["source"]}


def _players_block(players, pool, prefer):
    """Busca los mapas de cada jugador en paralelo."""
    with ThreadPoolExecutor(max_workers=4) as ex:
        recs = list(ex.map(lambda p: player(p.get("steamid"), p.get("faceit_id"), prefer), players))
    return recs


def _detail(rows, mine_p, mine_r, riv_p, riv_r, pool):
    for r in rows:
        m = r["map"]
        r["mine_who"] = [w for w in (_who(p.get("name"), rec, m, pool) for p, rec in zip(mine_p, mine_r)) if w]
        r["rival_who"] = [w for w in (_who(p.get("name"), rec, m, pool) for p, rec in zip(riv_p, riv_r)) if w]
    return rows


# ---------------------------------------------------------------- FACEIT en vivo
def _faceit_me():
    from . import faceit
    prof = faceit.cached_profile()
    return (prof or {}).get("player_id")


def _ongoing(pid):
    req = urllib.request.Request(LIVE_URL.format(pid), headers={"User-Agent": "cs2stats-local", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        d = json.loads(r.read().decode())
    pay = d.get("payload") or {}
    found = []
    for state, items in (pay.items() if isinstance(pay, dict) else []):
        for it in items or []:
            if isinstance(it, dict) and it.get("id"):
                found.append((state, it))
    return found


def faceit_live(force=False):
    """Partida de FACEIT en curso (sala o veto): rivales y mapas recomendados. Caché de 15 s."""
    from . import faceit
    if not force and time.time() - _live["t"] < 15 and _live["data"] is not None:
        return _live["data"]
    with _lock:
        out = _faceit_live()
        _live.update(t=time.time(), data=out)
    return out


def _faceit_live():
    from . import faceit
    pid = _faceit_me()
    if not faceit.api_key() or not pid:
        return {"active": False, "reason": "Falta la clave de FACEIT o tu perfil de FACEIT" if not faceit.api_key() else "Sin perfil de FACEIT"}
    try:
        found = _ongoing(pid)
    except Exception as e:
        return {"active": False, "reason": f"No se pudo mirar FACEIT: {str(e)[:80]}"}
    if not found:
        return {"active": False}
    state, it = found[0]
    mid = it["id"]
    m = faceit._get(f"/matches/{mid}") or {}
    teams = m.get("teams") or {}
    fac = {}
    for fk, t in teams.items():
        fac[fk] = [{"name": p.get("nickname") or p.get("game_player_name"), "faceit_id": p.get("player_id"),
                    "steamid": p.get("game_player_id"), "level": p.get("game_skill_level"), "avatar": p.get("avatar")}
                   for p in t.get("roster") or []]
    my_f = next((fk for fk, ps in fac.items() if any(p["faceit_id"] == pid for p in ps)), None)
    if not my_f:
        return {"active": False, "reason": "No se encontró tu equipo en la sala"}
    riv_f = next((fk for fk in fac if fk != my_f), None)
    vm = ((m.get("voting") or {}).get("map") or {})
    pool = [norm_map(e.get("class_name") or e.get("game_map_id") or e.get("guid") or e.get("name")) for e in vm.get("entity") or vm.get("entities") or []]
    pool = [p for p in pool if p] or ["de_ancient", "de_anubis", "de_dust2", "de_inferno", "de_mirage", "de_nuke", "de_train"]
    picked = [norm_map(x) for x in vm.get("pick") or []]
    mine_p, riv_p = fac[my_f], fac.get(riv_f) or []
    mine_r = _players_block(mine_p, pool, "faceit")
    riv_r = _players_block(riv_p, pool, "faceit")
    rows = _detail(veto(mine_r, riv_r, pool), mine_p, mine_r, riv_p, riv_r, pool)
    out = {"active": True, "platform": "faceit", "state": m.get("status") or state, "match_id": mid,
           "url": (m.get("faceit_url") or "").replace("{lang}", "es"), "picked": picked,
           "team": {"name": (teams.get(my_f) or {}).get("name"), "players": mine_p},
           "rival": {"name": (teams.get(riv_f) or {}).get("name"), "players": riv_p},
           "known": {"mine": sum(1 for r in mine_r if r), "rival": sum(1 for r in riv_r if r)},
           "sources": sorted({r["source"] for r in mine_r + riv_r if r}),
           "maps": rows}
    _maybe_notify(out)
    return out


def _maybe_notify(d):
    if not d.get("active") or d["match_id"] in _live["notified"] or db.get_setting("veto_notify", "1") != "1":
        return
    if str(d.get("state") or "").upper() not in ("VOTING", "CONFIGURING", "READY", "CHECK_IN", "SUBSTITUTION"):
        return
    _live["notified"].add(d["match_id"])
    bans = [r["map"] for r in d["maps"][::-1][:2]]
    pick = d["maps"][0]["map"] if d["maps"] else None
    nice = lambda m: (m or "").replace("de_", "").capitalize()
    try:
        from .utils_extra import notify
        notify("FACEIT: veto", f"Banea {nice(bans[0])} y {nice(bans[1])}; el mejor para tu equipo, {nice(pick)}." if len(bans) == 2 and pick
               else "Tu partida de FACEIT está lista para el veto.")
    except Exception:
        traceback.print_exc()


def start_background():
    """Mira cada 20 s si hay partida de FACEIT mientras CS2 está abierto (para avisar del veto)."""
    def loop():
        time.sleep(45)
        while True:
            try:
                from datetime import datetime
                from . import faceit, gsi
                last = gsi.live.get("last")             # CS2 manda datos al menos cada 30 s mientras está abierto
                open_ = bool(last) and (datetime.now() - datetime.fromisoformat(last)).total_seconds() < 90
                if open_ and faceit.api_key() and _faceit_me():
                    faceit_live(force=True)
            except Exception:
                traceback.print_exc()
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="scouting").start()


# ---------------------------------------------------------------- Premier: tu grupo
def mates_candidates(days=365, min_n=2):
    """Compañeros con los que has jugado varias veces en tu equipo (tus demos), para elegir tu grupo."""
    rows = db.q("""SELECT mp.steamid, mp.name, COUNT(*) n, MAX(m.played_at) last,
                          SUM(CASE WHEN m.result='W' THEN 1 ELSE 0 END) w
                   FROM match_players mp JOIN matches m ON m.id = mp.match_id
                   WHERE mp.my_team=1 AND mp.is_me=0 AND m.played_at >= date('now', ?)
                   GROUP BY mp.steamid HAVING n >= ? ORDER BY n DESC, last DESC LIMIT 12""", (f"-{days} days", min_n))
    return rows


def premier_plan(mates=()):
    from .analysis import maps_veto
    v = maps_veto("premier")
    pool = [norm_map(m["map"]) for m in v.get("maps", []) if m.get("in_pool")]
    if len(pool) < 3:
        return {"maps": [], "pool": pool}
    me = from_me("premier")
    names = {r["steamid"]: r["name"] for r in mates_candidates(days=3650, min_n=1)}
    mp = [{"steamid": s, "name": names.get(s) or s} for s in mates]
    recs = [me] + _players_block(mp, pool, "leetify")
    rows = veto(recs, [], pool)
    rows = _detail(rows, [{"name": "Tú"}] + mp, recs, [], [], pool)
    return {"maps": rows, "pool": pool, "known": sum(1 for r in recs if r), "players": len(recs),
            "sources": sorted({r["source"] for r in recs if r}), "leetify_key": bool(__import__("cs2stats.leetify", fromlist=["key"]).key())}


_mem = {}            # steamid → (mapas del jugador, cuándo): lo ya buscado en esta sesión
_busy = set()


def _fill(sids):
    for sid in sids:
        try:
            _mem[sid] = (player(sid, None, "leetify"), time.time())
        except Exception:
            traceback.print_exc()
        finally:
            _busy.discard(sid)


def on_map(steamids, mp):
    """Historial de cada jugador en el mapa (lista de jugadores al cargar el mapa). No hace esperar: lo que no está
    aún se busca en segundo plano y sale en la siguiente actualización de la tarjeta (cada pocos segundos)."""
    mp = norm_map(mp)
    if not mp:
        return {}
    todo = [s for s in steamids if (s not in _mem or time.time() - _mem[s][1] > TTL) and s not in _busy]
    if todo:
        _busy.update(todo)
        # De 4 en 4, como el resto de consultas (Leetify y FACEIT tienen límites por minuto)
        groups = [todo[i::4] for i in range(min(4, len(todo)))]
        for g in groups:
            threading.Thread(target=_fill, args=(g,), daemon=True, name="scouting-mapa").start()
    out = {}
    for s in steamids:
        rec = (_mem.get(s) or (None,))[0]
        if not rec:
            continue
        x = rec["maps"].get(mp) or {"n": 0, "w": 0}
        e = edges(rec, list({*rec["maps"].keys(), mp}))[mp]
        out[s] = {"n": x["n"], "wr": round(100 * x["w"] / x["n"]) if x["n"] else None, "share": round(100 * x["n"] / rec["n"]),
                  "total": rec["n"], "overall": round(100 * rec["wins"] / rec["n"]), "edge": round(100 * e[0], 1), "src": rec["source"]}
    return out
