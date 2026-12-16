import sqlite3
import threading
from .config import DB_PATH

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,              -- gsi | demo | gsi+demo
    status TEXT NOT NULL,              -- live | finished | incomplete
    demo_file TEXT UNIQUE,
    map TEXT, mode TEXT,
    played_at TEXT, ended_at TEXT,
    my_steamid TEXT, my_name TEXT,
    my_score INTEGER DEFAULT 0, enemy_score INTEGER DEFAULT 0,
    result TEXT,                       -- W | L | T
    rounds INTEGER DEFAULT 0,
    kills INTEGER DEFAULT 0, deaths INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
    hs_kills INTEGER, damage INTEGER, utility_damage INTEGER, enemies_flashed INTEGER,
    mvps INTEGER DEFAULT 0, score INTEGER DEFAULT 0,
    kast_rounds INTEGER, k2 INTEGER, k3 INTEGER, k4 INTEGER, k5 INTEGER,
    opening_kills INTEGER, opening_deaths INTEGER,
    rating REAL,
    premier_old INTEGER, premier_new INTEGER
);
CREATE TABLE IF NOT EXISTS match_players (
    match_id INTEGER, steamid TEXT, name TEXT, is_me INTEGER, my_team INTEGER,
    kills INTEGER, deaths INTEGER, assists INTEGER, hs_kills INTEGER,
    damage INTEGER, adr REAL, kast REAL, rating REAL, mvps INTEGER, premier INTEGER,
    PRIMARY KEY (match_id, steamid)
);
CREATE TABLE IF NOT EXISTS rounds (
    match_id INTEGER, num INTEGER, my_side TEXT, winner_side TEXT, won INTEGER,
    kills INTEGER, hs INTEGER, damage INTEGER, died INTEGER, reason TEXT,
    PRIMARY KEY (match_id, num)
);
CREATE TABLE IF NOT EXISTS weapon_kills (
    match_id INTEGER, weapon TEXT, kills INTEGER, hs INTEGER,
    PRIMARY KEY (match_id, weapon)
);
CREATE TABLE IF NOT EXISTS imported_files (
    path TEXT PRIMARY KEY, status TEXT, message TEXT, match_id INTEGER, at TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS gsi_events (      -- lo que llega en vivo: pos | kill | death | shots
    match_id INTEGER, ts REAL, type TEXT, x REAL, y REAL, z REAL,
    weapon TEXT, hs INTEGER, round INTEGER, side TEXT, n INTEGER
);
CREATE INDEX IF NOT EXISTS ix_gsi_events_match ON gsi_events(match_id);
CREATE TABLE IF NOT EXISTS match_spatial (   -- mapas de calor y aim (JSON), sale de la demo
    match_id INTEGER PRIMARY KEY, version INTEGER, data TEXT
);
"""


def connect():
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


MIGRATIONS = {
    "matches": {
        "external_id": "TEXT",        # id de partida en csstats.gg
        "csstats_rating": "REAL",
        "clutch_won": "INTEGER",
        "rank_value": "INTEGER",      # rango competitivo / nivel FACEIT
        "has_banned": "INTEGER",
        "money_earned": "INTEGER",    # $ del juego ganados (recompensas), registrado en vivo
        "money_spent": "INTEGER",     # $ del juego gastados en compras, registrado en vivo
        "rating_v": "INTEGER",        # versión del rating de la demo: 3 = rating 3.0 (winprob.py); vacío = 1.0
        "faceit_id": "TEXT",          # id de la partida en FACEIT (cs2stats/faceit.py)
        "faceit_elo": "INTEGER",      # tu ELO de FACEIT después de la partida (si se sabe)
        "faceit_delta": "INTEGER",    # ELO ganado o perdido en la partida (si se sabe)
        "demo_v": "INTEGER",          # versión del análisis de la demo (demo.DEMO_VERSION)
        "rating_t": "REAL",           # rating 3.0 solo con las rondas de T / de CT
        "rating_ct": "REAL",
        "rating_est": "INTEGER",      # 1 = rating estimado con las estadísticas (sin demo: csstats, FACEIT)
    },
    "match_players": {
        "premier_old": "INTEGER",     # Premier antes de la partida (la demo trae el de antes y el de después)
        "k2": "INTEGER", "k3": "INTEGER", "k4": "INTEGER", "k5": "INTEGER",   # rondas con 2, 3, 4 y 5 kills
        "rounds_t": "INTEGER", "rounds_ct": "INTEGER",   # rondas jugadas en cada lado
        "dmg_t": "INTEGER", "dmg_ct": "INTEGER",         # daño real en cada lado
        "rating_t": "REAL", "rating_ct": "REAL",
        "crosshair": "TEXT",          # código de su mira en la demo («CS…»); '' = la demo no la tenía (miras.py)
    },
    "rounds": {
        "my_equip": "INTEGER",        # valor de tu equipo al acabar la compra (demo)
        "team_equip": "REAL",         # media de tu equipo
        "enemy_equip": "REAL",        # media del rival
    },
    "weapon_kills": {
        "shots": "INTEGER",           # disparos tuyos con esa arma (demo)
        "hits": "INTEGER",            # disparos que dieron a un enemigo
    },
}

_conn = connect()
with _lock:
    _conn.executescript(SCHEMA)
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in _conn.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                _conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    _conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_matches_external ON matches(external_id)")
    _conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_matches_faceit ON matches(faceit_id)")
    _conn.execute("CREATE INDEX IF NOT EXISTS ix_matches_steamid ON matches(my_steamid)")
    _conn.commit()


# ---------------------------------------------------------------- una cuenta cada vez
# Las páginas de la app ven solo las partidas de la cuenta elegida (ajuste «cuenta_activa»): una segunda
# conexión tiene una vista temporal «matches» que tapa la tabla real y filtra por esa cuenta. Como el resto
# de tablas (rondas, armas, jugadores…) se consultan a través de matches, todo queda separado sin tocar
# cada consulta. Lo que funciona por detrás (GSI, importar demos, csstats, descargas) sigue viendo todas.
ACTIVE_KEY = "cuenta_activa"
_rconn = connect()
_rconn.execute(f"""CREATE TEMP VIEW matches AS SELECT * FROM main.matches
                   WHERE my_steamid IS NULL OR my_steamid = ''
                      OR my_steamid = (SELECT value FROM main.settings WHERE key='{ACTIVE_KEY}')
                      OR NOT EXISTS (SELECT 1 FROM main.settings WHERE key='{ACTIVE_KEY}' AND value != '')""")
_scope = threading.local()


def scoped(on=True):
    """Activa (o no) el filtro por cuenta para las lecturas de este hilo (cada petición de la web)."""
    _scope.on = on


def _rc():
    return _rconn if getattr(_scope, "on", False) else _conn


def active_account():
    return get_setting(ACTIVE_KEY) or None


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in _rc().execute(sql, args).fetchall()]


def q_all(sql, args=()):
    """Como q, pero viendo las partidas de todas las cuentas aunque se llame desde una página."""
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def ex(sql, args=()):
    with _lock:
        cur = _conn.execute(sql, args)
        _conn.commit()
        if "match_spatial" in sql:
            _spatial.clear()
        return cur.lastrowid


def insert(table, row, replace=False):
    cols = ", ".join(row)
    ph = ", ".join("?" for _ in row)
    verb = "INSERT OR REPLACE" if replace else "INSERT"
    return ex(f"{verb} INTO {table} ({cols}) VALUES ({ph})", tuple(row.values()))


def update(table, row, where, args):
    sets = ", ".join(f"{k}=?" for k in row)
    ex(f"UPDATE {table} SET {sets} WHERE {where}", tuple(row.values()) + tuple(args))


def get_setting(key, default=None):
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def set_setting(key, value):
    ex("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))


def transaction():
    """with db.transaction() as c: ... (bloquea y hace commit/rollback)."""
    class _T:
        def __enter__(self):
            _lock.acquire()
            return _conn
        def __exit__(self, et, e, tb):
            try:
                _conn.rollback() if et else _conn.commit()
            finally:
                _spatial.clear()   # pudo cambiar match_spatial
                _lock.release()
    return _T()


# ---------------------------------------------------------------- datos de las demos ya descodificados
# match_spatial guarda un JSON grande por partida (bajas, granadas, puntería, posiciones: ~1 MB). Varias
# páginas lo leían y descodificaban entero en cada visita; aquí se guarda ya descodificado en memoria y
# se vuelve a leer solo si esa partida cambia (versión distinta, escritura en la tabla u otro proceso).
_spatial = {}            # match_id -> (versión, datos)
_data_version = [None]


def with_spatial(rows, source="demo"):
    """A cada fila (con «id» y «sver» = versión de match_spatial) le añade «data» ya descodificado.
    Solo deja las de ese origen (None = todas). Los datos son compartidos: no modificarlos."""
    import json
    with _lock:
        dv = _conn.execute("PRAGMA data_version").fetchone()[0]   # cambia si otro proceso escribió
    if dv != _data_version[0]:
        _spatial.clear()
        _data_version[0] = dv
    need = [r["id"] for r in rows if (_spatial.get(r["id"]) or (None,))[0] != r["sver"]]
    if need:
        for x in q(f"SELECT match_id, version, data FROM match_spatial WHERE match_id IN ({','.join(str(int(i)) for i in need)})"):
            try:
                d = json.loads(x["data"])
            except ValueError:
                d = {}
            if (x["version"] or 0) < 5:
                # Antes de la versión 5 de importer.SPATIAL_VERSION el counter-strafe y la mira se medían de otra
                # forma (75 u/s con todas las armas; mira 250 ms antes del impacto): no se mezclan con los nuevos.
                # Las partidas cuya demo ya se borró se quedan sin esas dos (el resto de la puntería vale igual)
                for a in (d.get("aim") or {}).values():
                    a.pop("still", None)
                    a.pop("xhair", None)
            _spatial[x["match_id"]] = (x["version"], d)
    out = []
    for r in rows:
        d = (_spatial.get(r["id"]) or (None, {}))[1]
        if source is None or d.get("source") == source:
            r["data"] = d
            out.append(r)
    return out