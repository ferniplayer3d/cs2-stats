"""Eventos de una demo leídos de una sola pasada y compartidos.

Antes, las estadísticas, los mapas de calor y la Replay pedían cada evento por separado y demoparser2
recorría la demo entera (cientos de MB) en cada petición: unas 45 lecturas por demo. Aquí se piden
todos los eventos de una vez (una sola lectura) y se guardan un rato en memoria para que los tres
análisis de la misma demo los reutilicen.
"""
import threading
import time
from pathlib import Path

EVENTS = [
    "round_announce_match_start", "begin_new_match", "round_start", "round_freeze_end", "round_end",
    "round_officially_ended", "cs_win_panel_match", "rank_update",
    "player_death", "player_hurt", "player_blind", "weapon_fire",
    "bomb_pickup", "bomb_dropped", "bomb_planted", "bomb_defused", "bomb_exploded", "bomb_begindefuse", "bomb_beginplant",
    "smokegrenade_detonate", "smokegrenade_expired", "inferno_startburn", "inferno_expire",
    "flashbang_detonate", "hegrenade_detonate", "decoy_started", "decoy_detonate",
]
# Datos de los jugadores implicados (user_/attacker_/assister_ + campo) y de la partida en cada evento
PLAYER = ["X", "Y", "Z", "team_num", "velocity_X", "velocity_Y"]
OTHER = ["total_rounds_played"]
KEEP = 300   # segundos que se guardan en memoria (el importador analiza la misma demo varias veces seguidas)

_lock = threading.Lock()
_cache = {}  # clave de la demo -> (momento, {evento: [filas]})


def _key(path):
    p = Path(path)
    st = p.stat()
    return str(p.resolve()).lower(), st.st_size, st.st_mtime_ns


def _expire():
    now = time.time()
    for k in [k for k, (t, _) in _cache.items() if now - t > KEEP]:
        _cache.pop(k, None)


def _gc():
    with _lock:
        _expire()


def all_events(path, parser=None):
    """{evento: [filas como dict]} de toda la demo (incluidos los ticks anteriores al inicio de la partida)."""
    key = _key(path)
    with _lock:
        _expire()
        hit = _cache.get(key)
        if hit:
            return hit[1]
        if parser is None:
            from .demoparse import DemoParser
            parser = DemoParser(str(path))
        out = {name: [] for name in EVENTS}
        for name, df in parser.parse_events(EVENTS, player=PLAYER, other=OTHER):
            out[name] = df.to_dict("records") if df is not None and len(df) else []
        _cache.clear()          # una demo cada vez: la memoria no crece
        _cache[key] = (time.time(), out)
        tm = threading.Timer(KEEP + 5, _gc)
        tm.daemon = True
        tm.start()
        return out


def cached(path):
    """Los eventos ya leídos de esa demo, si siguen en memoria (sin volver a leerla)."""
    try:
        key = _key(path)
    except OSError:
        return None
    with _lock:
        hit = _cache.get(key)
        return hit[1] if hit else None


def get(path, name, parser=None):
    return all_events(path, parser).get(name, [])
