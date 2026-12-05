"""Idioma de lo que la app enseña fuera de la página: avisos de Windows y ventanas «Guardar como» / carpeta.

El idioma es el que eligió el usuario en Configuración → Idioma (preferencia de la interfaz «cs2fp.lang»,
guardada en ui_prefs). Usa el mismo diccionario que la página (static/lang/<idioma>.json) y las mismas
reglas, en pequeño: texto exacto, plantillas con {0}, {1}… y frases sueltas una a una.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from . import db

LANG_DIR = Path(__file__).resolve().parent.parent / "static" / "lang"
_SENT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9])")
_ES = re.compile(r"[áéíóúñ¿¡]|\b(de|la|el|los|las|en|con|por|para|tus?|una?|que|sin|del|al|se|y|o|es|ya|más|hay)\b", re.I)


def lang():
    try:
        v = json.loads(db.get_setting("ui_prefs") or "{}").get("cs2fp.lang")
    except (ValueError, AttributeError):
        v = None
    return v if v in ("es", "en") else "es"


@lru_cache(maxsize=4)
def _dict(code, mtime):
    d = json.loads((LANG_DIR / f"{code}.json").read_text(encoding="utf-8"))
    exact, pats = {}, []
    for k, v in d.items():
        k = re.sub(r"\s+", " ", k).strip()
        if not re.search(r"\{\d\}", k):
            exact[k] = v
            continue
        parts = re.split(r"(\{\d\})", k)
        rx = "".join("(.*?)" if i % 2 else re.escape(p) for i, p in enumerate(parts))
        lit = "".join(parts[::2])
        pats.append((re.compile("^" + rx + "$", re.S), v, max(parts[::2], key=len), len(re.sub(r"\s", "", lit)) < 4))
    pats.sort(key=lambda p: -len(p[2]))
    return exact, pats


def t(s, code=None):
    """Traduce un texto en español al idioma elegido (si no hay traducción, lo deja como está)."""
    code = code or lang()
    if code == "es" or not s:
        return s
    try:
        f = LANG_DIR / f"{code}.json"
        exact, pats = _dict(code, f.stat().st_mtime)
    except (OSError, ValueError):
        return s
    return _tr(str(s), exact, pats, 0)


def _tr(s, exact, pats, depth):
    core = re.sub(r"\s+", " ", s).strip()
    if not core or depth > 5:
        return s
    out = _core(core, exact, pats, depth)
    if out is None:
        return s
    return s[:len(s) - len(s.lstrip())] + out + s[len(s.rstrip()):]


def _core(core, exact, pats, depth, split=True):
    if core in exact:
        return exact[core]
    for rx, v, key, loose in pats:
        if key and key not in core:
            continue
        m = rx.match(core)
        if not m:
            continue
        groups, ok = [], True
        for g in m.groups():
            tg = _tr(g, exact, pats, depth + 1)
            if tg == g and ((loose and re.search(r"[a-záéíóúñ]", g, re.I)) or _ES.search(g) or _SENT.search(g.strip())):
                ok = False
                break
            groups.append(tg)
        if ok:
            return re.sub(r"\{(\d)\}", lambda x: groups[int(x.group(1))] if int(x.group(1)) < len(groups) else "", v)
    parts = _SENT.split(core) if split else [core]
    if len(parts) > 1:
        # Varias frases: de cada posición, el trozo más largo que tenga traducción (hay claves de varias frases)
        out, i, hit = [], 0, False
        while i < len(parts):
            for j in range(len(parts), i, -1):
                r = _core(" ".join(parts[i:j]), exact, pats, depth + 1, split=False)
                if r is not None:
                    out.append(r); i = j; hit = True
                    break
            else:
                out.append(parts[i]); i += 1
        if hit:
            return " ".join(out)
    if "; " in core:
        parts = core.split("; ")
        out = [_tr(p, exact, pats, depth + 1) for p in parts]
        if out != parts:
            return "; ".join(out)
    return None
