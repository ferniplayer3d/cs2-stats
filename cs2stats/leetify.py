"""API pública de Leetify (api-public.cs-prod.leetify.com).

Desde finales de 2026 exige una clave (gratis, en leetify.com/app/developer), enviada como
«Authorization: Bearer <clave>». Sin ella responde 401 a todo. Límites por clave: 60 consultas por minuto
y 10.000 al día; al pasarse da 429 con Retry-After. Aquí se espacian las consultas para no llegar al límite
por minuto, y un 429 deja la API en pausa el tiempo que diga.

- /v3/profile?steam64_id=…          perfil (rangos, puntería, preaim, reacción, últimas partidas)
- /v3/profile/matches?steam64_id=…  historial de partidas (mapa, resultado, origen: Premier, FACEIT…)
"""
import collections
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import db

BASE = "https://api-public.cs-prod.leetify.com"
UA = "cs2stats-local"
PER_MIN = 55                 # su límite es 60 por minuto: se deja margen
_lock = threading.Lock()
_state = {"calls": collections.deque(), "pause_until": 0.0}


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
    with _lock:                                   # como mucho PER_MIN consultas en 60 s (todas las hebras)
        now = time.time()
        if now < _state["pause_until"]:
            raise urllib.error.HTTPError(url, 429, "Límite de Leetify", {}, None)
        calls = _state["calls"]
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= PER_MIN:
            time.sleep(max(0.0, 60 - (now - calls[0]) + 0.05))
            calls.popleft()
        calls.append(time.time())
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Authorization": f"Bearer {k}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode()
            # /api-key/validate responde «OK» en texto, no JSON
            if "json" not in (r.headers.get("Content-Type") or ""):
                return body
            return json.loads(body)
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
    """Historial de partidas con los 10 jugadores (pesado: ~180 KB por 100 partidas). Sin «outcome»: el resultado sale
    de team_scores y del initial_team_number de cada jugador. Para mapa y resultado basta el perfil (recent_matches)."""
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
