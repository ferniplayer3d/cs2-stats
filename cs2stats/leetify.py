"""API pública de Leetify (api-public.cs-prod.leetify.com).

Desde finales de 2026 exige una clave (gratis, en leetify.com/app/developer), enviada como
«Authorization: Bearer <clave>». Sin ella responde 401 a todo. Límites por clave: 60 consultas por minuto
y 10.000 al día; al pasarse da 429 con Retry-After. Aquí se espacian las consultas para no llegar al límite
por minuto, y un 429 deja la API en pausa el tiempo que diga.

- /v3/profile?steam64_id=…          perfil (rangos, puntería, preaim, reacción, últimas partidas)
- /v3/profile/matches?steam64_id=…  historial de partidas (mapa, resultado, origen: Premier, FACEIT…)
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import db

BASE = "https://api-public.cs-prod.leetify.com"
UA = "cs2stats-local"
MIN_GAP = 1.05               # 60 por minuto como mucho
_lock = threading.Lock()
_state = {"last": 0.0, "pause_until": 0.0}


class NoKey(Exception):
    pass


def key():
    return (db.get_setting("leetify_api_key") or "").strip() or None


def masked():
    k = key()
    return ("•" * 8 + k[-4:]) if k else None


def _request(path, params=None, k=None, timeout=12):
    k = k or key()
    if not k:
        raise NoKey()
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with _lock:                                   # espaciado entre consultas (todas las hebras)
        now = time.time()
        if now < _state["pause_until"]:
            raise urllib.error.HTTPError(url, 429, "Límite de Leetify", {}, None)
        wait = _state["last"] + MIN_GAP - now
        if wait > 0:
            time.sleep(wait)
        _state["last"] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Authorization": f"Bearer {k}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 429:
            try:
                ra = float(e.headers.get("Retry-After") or 60)
            except (TypeError, ValueError):
                ra = 60
            _state["pause_until"] = time.time() + min(ra, 3600)
        if e.code == 401 and k == key():             # la guardada dejó de valer (no al probar una nueva)
            db.set_setting("leetify_status", "La clave de Leetify no es válida")
        raise


def validate(k):
    """(ok, mensaje) para una clave nueva."""
    try:
        _request("/api-key/validate", k=k)
        return True, "Clave válida"
    except urllib.error.HTTPError as e:
        return False, "Leetify dice que la clave no es válida" if e.code == 401 else f"Leetify respondió {e.code}"
    except Exception as e:
        return False, f"No se pudo comprobar: {str(e)[:80]}"


def profile(sid):
    """Perfil público, o {"_missing"} (no registrado / privado), {"_nokey"} o {"_error"}."""
    try:
        return _request("/v3/profile", {"steam64_id": sid})
    except NoKey:
        return {"_nokey": True}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"_missing": True}
        return {"_error": f"HTTP {e.code}"}
    except Exception as e:
        return {"_error": str(e)[:80]}


def matches(sid):
    """Historial de partidas: [{finished_at, data_source, outcome, map_name, rank, rank_type, …}] o None."""
    try:
        d = _request("/v3/profile/matches", {"steam64_id": sid})
    except NoKey:
        return None
    except urllib.error.HTTPError:
        return None
    except Exception:
        return None
    if isinstance(d, dict):
        d = d.get("matches") or d.get("data") or []
    return d if isinstance(d, list) else None
