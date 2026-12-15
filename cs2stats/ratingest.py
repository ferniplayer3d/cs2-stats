"""Rating 3.0 estimado para las partidas sin demo (csstats, FACEIT, en vivo).

El rating 3.0 de verdad necesita la demo (probabilidad de ganar la ronda en cada momento, economía, tradeos).
Sin ella, csstats da su propio rating (otra escala: de media 0,11 más alto que el nuestro en las mismas
partidas) y FACEIT ninguno. Para que tendencias, medias y mapas usen una sola escala, se estima el 3.0 con
lo que trae el marcador: bajas, muertes y asistencias por ronda, ADR, rondas de 3, 4 y 5 bajas, clutches
ganados, MVP y rondas que ganó tu equipo.

La regresión se ajusta con las actuaciones de los 10 jugadores de cada partida con demo (con 34 partidas,
335 actuaciones) y se vuelve a ajustar sola cuando hay más. Si a una partida le falta algún dato (FACEIT no
da el daño de partidas antiguas; el GSI tampoco da las rondas de 3 bajas), se ajusta otra regresión solo
con lo que hay. Validación dejando fuera cada partida entera: error medio 0,041 con ADR y 0,045 sin él
(escalar el rating de csstats fallaba 0,068 en las mismas partidas).

matches.rating guarda el estimado y matches.rating_est el nº de partidas del modelo que lo calculó (NULL =
rating 3.0 de la demo). csstats_rating sigue guardando el de csstats tal cual.
"""
import json
import math
import threading
from collections import defaultdict

from . import db

KEY = "rating_est_model"
VERSION = 1
REBUILD_EVERY = 5          # partidas con demo nuevas para volver a ajustar
MIN_MATCHES = 10
LAMBDA = 0.1               # regularización (ridge) de la regresión
# Columnas de la regresión y qué dato de la partida necesita cada una
FEATURES = ["kpr", "dpr", "apr", "multi", "clutch", "mvp", "win", "adr"]
NEEDS = {"multi": ("k3", "k4", "k5"), "clutch": ("clutch_won",), "adr": ("damage",)}
# De serie (antes de tener MIN_MATCHES partidas con demo): ajustado el 15 dic 2026 con 34 partidas y 335
# actuaciones. Pesos [constante, …] en el orden de FEATURES de cada variante y su error (RMSE, validación)
DEFAULT = {"matches": 34, "fits": {
    "kpr,dpr,apr,mvp,win": [0.7701, 1.0213, -0.805, 0.2215, 0.1585, 0.0405],
    "kpr,dpr,apr,multi,mvp,win": [0.8057, 0.9488, -0.8121, 0.2057, 0.0525, 0.1011, 0.0477],
    "kpr,dpr,apr,clutch,mvp,win": [0.7621, 1.0205, -0.798, 0.2202, 0.3836, 0.1136, 0.0413],
    "kpr,dpr,apr,mvp,win,adr": [0.7582, 0.7743, -0.8332, 0.0932, 0.1453, 0.0659, 0.2882],
    "kpr,dpr,apr,multi,clutch,mvp,win": [0.7975, 0.9495, -0.8054, 0.2048, 0.0514, 0.3558, 0.0606, 0.0483],
    "kpr,dpr,apr,multi,mvp,win,adr": [0.7926, 0.7187, -0.8384, 0.085, 0.0498, 0.0916, 0.0713, 0.2728],
    "kpr,dpr,apr,clutch,mvp,win,adr": [0.7479, 0.7565, -0.8268, 0.0828, 0.4573, 0.0909, 0.0686, 0.3078],
    "kpr,dpr,apr,multi,clutch,mvp,win,adr": [0.7819, 0.7037, -0.8322, 0.0756, 0.0483, 0.4273, 0.0423, 0.0737, 0.2916]},
    "cv": {"kpr,dpr,apr,mvp,win": 0.06, "kpr,dpr,apr,multi,mvp,win": 0.055, "kpr,dpr,apr,clutch,mvp,win": 0.058,
           "kpr,dpr,apr,mvp,win,adr": 0.056, "kpr,dpr,apr,multi,clutch,mvp,win": 0.053,
           "kpr,dpr,apr,multi,mvp,win,adr": 0.051, "kpr,dpr,apr,clutch,mvp,win,adr": 0.053,
           "kpr,dpr,apr,multi,clutch,mvp,win,adr": 0.048}}
_lock = threading.Lock()
_cache = {"model": None, "fits": {}}


# ---------------------------------------------------------------- actuaciones de las partidas con demo
def _clutch_winners(rd):
    """Jugadores que se quedaron solos con algún rival vivo y ganaron la ronda."""
    side = {p["id"]: p["side"] for p in rd["players"] if p.get("side") in ("CT", "T") and p.get("id")}
    alive, alone = set(side), set()
    for k in sorted(rd["kills"], key=lambda k: k["t"]):
        alive.discard(k["v"])
        for sd in ("CT", "T"):
            mine = [s for s in alive if side[s] == sd]
            if len(mine) == 1 and any(side[s] != sd for s in alive):
                alone.add(mine[0])
    return {s for s in alone if rd.get("winner") == side.get(s)}


def _rows_of(data, players):
    """Una fila por jugador: lo que daría su marcador y su rating 3.0 de la demo."""
    P = defaultdict(lambda: {"k": 0, "d": 0, "a": 0, "r": defaultdict(int), "cl": 0, "won": 0, "n": 0})
    for rd in data["rounds"]:
        side = {p["id"]: p["side"] for p in rd["players"] if p.get("side") in ("CT", "T") and p.get("id")}
        kk = defaultdict(int)
        for k in rd["kills"]:
            if k.get("tk"):
                continue
            if k.get("a") and k["a"] != k["v"]:
                kk[k["a"]] += 1
            if k.get("as"):
                P[k["as"]]["a"] += 1
            P[k["v"]]["d"] += 1
        for s, c in kk.items():
            P[s]["k"] += c
            P[s]["r"][min(c, 5)] += 1
        for s in _clutch_winners(rd):
            P[s]["cl"] += 1
        for s, sd in side.items():
            P[s]["n"] += 1
            P[s]["won"] += rd.get("winner") == sd
    n = len(data["rounds"])
    out = []
    for s, x in P.items():
        r = players.get(s)
        if not r or r.get("rating") is None or not x["n"] or r.get("adr") is None:
            continue
        out.append({"kpr": x["k"] / n, "dpr": x["d"] / n, "apr": x["a"] / n,
                    "multi": (9 * x["r"][3] + 16 * x["r"][4] + 25 * x["r"][5]) / n, "clutch": x["cl"] / n,
                    "mvp": (r.get("mvps") or 0) / n, "win": x["won"] / x["n"], "adr": r["adr"] / 100,
                    "y": r["rating"], "g": data.get("match_id")})
    return out


def build():
    """Ajusta el modelo con todas las partidas con rating 3.0 de la demo y lo guarda."""
    from . import replay, winprob
    rows, n_m = [], 0
    for m in db.q_all("SELECT id FROM matches WHERE rating_v=? ORDER BY id", (winprob.RATING_V,)):
        if not replay.available(m["id"]):
            continue
        try:
            data = replay.load(m["id"])
        except Exception:
            continue
        if not data or not data.get("rounds"):
            continue
        data["match_id"] = m["id"]
        players = {str(r["steamid"]): r for r in db.q_all("SELECT * FROM match_players WHERE match_id=?", (m["id"],))}
        rs = _rows_of(data, players)
        if rs:
            rows += rs
            n_m += 1
    if n_m < MIN_MATCHES:
        return None
    model = {"v": VERSION, "matches": n_m, "rows": [[round(r[f], 4) for f in FEATURES] + [r["y"], r["g"]] for r in rows]}
    # Error esperado (validación dejando fuera cada partida) de las variantes de csstats y de FACEIT
    model["cv"] = {",".join(fs): round(_cv(model, fs), 3) for fs in (FEATURES, [f for f in FEATURES if f not in ("adr", "clutch")])}
    db.set_setting(KEY, json.dumps(model, separators=(",", ":")))
    with _lock:
        _cache["model"], _cache["fits"] = model, {}
    return model


def _model(default=True):
    """El modelo ajustado con tus partidas (o, si aún no lo hay, el de serie)."""
    with _lock:
        if _cache["model"] is None:
            try:
                raw = db.get_setting(KEY)
                _cache["model"] = json.loads(raw) if raw else False
            except ValueError:
                _cache["model"] = False
        return _cache["model"] or (DEFAULT if default else None)


# ---------------------------------------------------------------- regresión
def _solve(X, y, lam=LAMBDA):
    k = len(X[0])
    A = [[sum(x[i] * x[j] for x in X) + (lam if i == j and i else 0.0) for j in range(k)] for i in range(k)]
    b = [sum(x[i] * yy for x, yy in zip(X, y)) for i in range(k)]
    M = [A[i] + [b[i]] for i in range(k)]
    for c in range(k):
        p = max(range(c, k), key=lambda q: abs(M[q][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12:
            continue
        for q in range(k):
            if q != c and M[q][c]:
                f = M[q][c] / M[c][c]
                M[q] = [a - f * bb for a, bb in zip(M[q], M[c])]
    return [M[i][k] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(k)]


def _xy(model, fs, skip=None):
    idx = [FEATURES.index(f) for f in fs]
    X, y = [], []
    for r in model["rows"]:
        if skip is not None and r[-1] == skip:
            continue
        X.append([1.0] + [r[i] for i in idx])
        y.append(r[-2])
    return X, y


def _fit(model, fs):
    key = ",".join(fs)
    if not model.get("rows"):
        return model["fits"].get(key) or DEFAULT["fits"][key]
    with _lock:
        w = _cache["fits"].get(key)
    if w is None:
        w = _solve(*_xy(model, fs))
        with _lock:
            _cache["fits"][key] = w
    return w


def _cv(model, fs):
    """Raíz del error cuadrático medio dejando fuera cada partida."""
    idx = [FEATURES.index(f) for f in fs]
    err = []
    for g in sorted({r[-1] for r in model["rows"]}):
        w = _solve(*_xy(model, fs, skip=g))
        for r in model["rows"]:
            if r[-1] == g:
                err.append(w[0] + sum(a * r[i] for a, i in zip(w[1:], idx)) - r[-2])
    return math.sqrt(sum(e * e for e in err) / len(err)) if err else None


# ---------------------------------------------------------------- estimar una partida
def features(m):
    """Lo que hay en el marcador de una partida (fila de matches), por ronda. None si no hay lo mínimo."""
    n = m.get("rounds") or ((m.get("my_score") or 0) + (m.get("enemy_score") or 0))
    if not n or m.get("kills") is None or m.get("deaths") is None:
        return None
    x = {"kpr": m["kills"] / n, "dpr": m["deaths"] / n, "apr": (m.get("assists") or 0) / n,
         "mvp": (m.get("mvps") or 0) / n}
    ms, es = m.get("my_score"), m.get("enemy_score")
    x["win"] = ms / (ms + es) if ms is not None and es is not None and ms + es else 0.5
    if all(m.get(k) is not None for k in NEEDS["multi"]):
        x["multi"] = (9 * m["k3"] + 16 * m["k4"] + 25 * m["k5"]) / n
    if m.get("clutch_won") is not None:
        x["clutch"] = m["clutch_won"] / n
    if m.get("damage"):
        x["adr"] = m["damage"] / n / 100
    return x


def estimate(m):
    """Rating 3.0 estimado de una partida (fila de matches) o None."""
    model = _model()
    x = features(m)
    if not model or not x:
        return None
    fs = [f for f in FEATURES if f in x]
    w = _fit(model, fs)
    return round(max(0.0, w[0] + sum(a * x[f] for a, f in zip(w[1:], fs))), 2)


def backfill():
    """Estima el rating de las partidas sin rating 3.0 de la demo (y lo rehace si el modelo cambió).
    Antes vuelve a ajustar el modelo si hay REBUILD_EVERY partidas con demo más. Devuelve cuántas cambió."""
    from . import replay, winprob
    own = _model(default=False)
    have = sum(1 for r in db.q_all("SELECT id FROM matches WHERE rating_v=?", (winprob.RATING_V,))
               if replay.available(r["id"]))
    if have >= MIN_MATCHES and (not own or own.get("v") != VERSION or have >= own["matches"] + REBUILD_EVERY
                                or have < own["matches"]):
        own = build() or own
    model = own or DEFAULT
    stamp = model["matches"]
    rows = db.q_all("""SELECT * FROM matches WHERE status='finished' AND rating_v IS NULL
                       AND (rating_est IS NULL OR rating_est != ?)""", (stamp,))
    n = 0
    with db.transaction() as c:
        for m in rows:
            r = estimate(m)
            if r is None:
                continue
            c.execute("UPDATE matches SET rating=?, rating_est=? WHERE id=?", (r, stamp, m["id"]))
            n += 1
    return n


def info():
    """Para la interfaz: con cuántas partidas se ajustó y el error esperado."""
    model = _model()
    cv = model.get("cv") or {}
    return {"matches": model["matches"], "players": len(model.get("rows") or []) or None, "own": model is not DEFAULT,
            "err": cv.get(",".join(FEATURES)), "err_faceit": cv.get(",".join(f for f in FEATURES if f not in ("adr", "clutch")))}
