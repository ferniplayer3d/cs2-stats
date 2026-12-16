"""Móvil con el PC apagado, nivel 1: qué guardar en el móvil al sincronizar.

El móvil ya guarda lo que va viendo (static/sw.js). Al sincronizar (sola al abrir la app en casa o con el botón
«Sincronizar ahora») se le pide al PC esta lista y el móvil descarga todo de una vez: las pestañas con los
filtros que tenga puestos, el detalle de las últimas partidas, las repeticiones 2D de las más recientes, los
radares y callouts de tus mapas y los iconos de armas. Así con el PC apagado se puede ver casi todo, no solo lo
que se abrió antes.

Nivel 2 (opcional, lo activa el usuario en el PC): el móvil también se lleva tus claves de FACEIT y Leetify
para consultar tus partidas nuevas directamente a esas webs cuando el PC está apagado. Solo se dan al móvil
que ya entró con el PIN y solo si está activado.
"""
import re
from pathlib import Path

from . import db

STATIC = Path(__file__).resolve().parent.parent / "static"
MATCHES = 40          # partidas con su detalle
REPLAYS = 2           # repeticiones 2D completas (cada ronda es un archivo)
KEY_KEYS = "movil_claves"

# Lo que la app pide con los filtros de arriba (modo, mapa, últimas N): «{q}» lo pone el móvil con los suyos
FILTERED = ["/api/summary?{q}", "/api/matches?{q}", "/api/extras/zones?{q}", "/api/extras/aim?{q}",
            "/api/extras/duels?{q}", "/api/extras/economy?{q}", "/api/sessions?{q}", "/api/stats/teammates?{q}",
            "/api/analysis/highlights?{q}", "/api/analysis/grenades?{q}", "/api/analysis/mistakes?{q}",
            "/api/analysis/training?{q}", "/api/analysis/economy-rounds?{q}", "/api/analysis/estilo?{q}",
            "/api/analysis/level?{q}", "/api/analysis/advantage?{q}", "/api/analysis/roles?{q}"]
FIXED = ["/api/status", "/api/status?cuentas=1", "/api/live", "/api/money", "/api/xp", "/api/tilt", "/api/goals",
         "/api/inventory", "/api/faceit", "/api/achievements", "/api/retos", "/api/mes", "/api/wrapped",
         "/api/news", "/api/heat", "/api/stats/maps", "/api/stats/forecast", "/api/analysis/postmatch",
         "/api/replay/matches", "/api/callouts", "/api/lineups", "/api/binds", "/api/economia", "/api/miras",
         "/api/remote"]


def _shell():
    """La página y sus archivos (lo que carga index.html), en la misma forma en que los pide el navegador."""
    out = ["/", "/static/manifest.json", "/static/favicon.png", "/static/icons/icon-192.png",
           "/static/icons/apple-touch-icon.png"]
    try:
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        out += re.findall(r'(?:src|href)="(/static/[^"#]+)"', html)
    except OSError:
        pass
    try:
        from . import i18n
        if i18n.lang() == "en":
            out.append("/static/lang/en.json")
    except Exception:
        pass
    return list(dict.fromkeys(out))


def sync_list():
    rows = db.q(f"SELECT id, map, rounds, my_score, enemy_score FROM matches WHERE status != 'live' "
                f"ORDER BY played_at DESC LIMIT {MATCHES}")
    data = list(FIXED)
    data += [f"/api/match/{r['id']}" for r in rows]
    # Mapas que juegas: radar (y su piso de abajo), callouts, tu rendimiento por zona, dónde te matan y lineups
    maps = [r["map"] for r in db.q("""SELECT map, COUNT(*) n FROM matches WHERE map LIKE 'de\\_%' ESCAPE '\\'
                                       GROUP BY map ORDER BY n DESC LIMIT 8""")]
    images = []
    try:
        from . import radar
        for mp in maps:
            images.append(f"/api/radar/{mp}")
            ov = radar.overview(mp)
            if ov and ov.get("lower_max_z") is not None:
                images.append(f"/api/radar/{mp}?layer=lower")
    except Exception:
        pass
    try:
        from . import callouts
        have = {m["map"] for m in callouts.available()}
    except Exception:
        have = set()
    for mp in maps:
        if mp in have:
            data += [f"/api/callouts/{mp}", f"/api/callouts/{mp}/stats", f"/api/practica/{mp}"]
        data.append(f"/api/lineups/map/{mp}")
    # Repeticiones 2D de las últimas partidas ya preparadas (no se manda preparar ninguna desde aquí)
    try:
        from . import replay
        n = 0
        for r in db.q("SELECT id, my_score, enemy_score, rounds FROM matches WHERE demo_file IS NOT NULL ORDER BY played_at DESC LIMIT 12"):
            if n >= REPLAYS:
                break
            if not replay.available(r["id"]):
                continue
            n += 1
            rounds = r["rounds"] or ((r["my_score"] or 0) + (r["enemy_score"] or 0))
            data += [f"/api/replay/{r['id']}", f"/api/replay/{r['id']}/notes"]
            data += [f"/api/replay/{r['id']}/round/{k}" for k in range(1, int(rounds) + 1)]
    except Exception:
        pass
    # Iconos de las armas con las que has matado (los usan casi todas las tablas)
    for w in db.q("SELECT weapon, SUM(kills) n FROM weapon_kills GROUP BY weapon ORDER BY n DESC LIMIT 45"):
        if w["weapon"]:
            images.append(f"/api/weapon-icon/{w['weapon']}")
    latest = db.q1("SELECT MAX(played_at) t FROM matches WHERE status='finished'")
    return {"shell": _shell(), "filtered": FILTERED, "data": list(dict.fromkeys(data)), "images": images,
            "keys": keys_for_phone(), "latest": latest["t"] if latest else None}


# ------------------------------------------------------------------ nivel 2: claves para el móvil
def keys_enabled():
    return db.get_setting(KEY_KEYS) == "1"


def set_keys_enabled(on):
    db.set_setting(KEY_KEYS, "1" if on else "0")


def keys_for_phone():
    """Lo que el móvil necesita para preguntar a FACEIT y Leetify sin el PC (solo si está activado)."""
    if not keys_enabled():
        return None
    out = {}
    try:
        from . import faceit
        k = faceit.api_key()
        prof = faceit.cached_profile() or {}
        pid = prof.get("player_id") or ""
        if k and pid:
            out["faceit"] = {"key": k, "player_id": pid, "nickname": prof.get("nickname") or "",
                             "elo": prof.get("elo"), "level": prof.get("level")}
    except Exception:
        pass
    try:
        from . import leetify
        k = leetify.key()
        sid = db.active_account() or db.get_setting("gsi_steamid") or ""
        if k and sid:
            out["leetify"] = {"key": k, "steam64": sid}
    except Exception:
        pass
    return out or None
