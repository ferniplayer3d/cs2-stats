"""Binds (apartado Binds → Teclas): tus binds actuales de CS2 y el plan que preparas en la app.

Solo se LEEN (nunca se escriben) los archivos de CS2: los binds por defecto (game\\csgo\\cfg\\user_keys_default.vcfg)
y los tuyos, que CS2 guarda en Steam\\userdata\\<id>\\730\\local\\cfg\\cs2_user_keys_0_slot0.vcfg. Lo que preparas
se guarda en la base de datos de la app; para aplicarlo se pega en la consola de CS2 (CS2 guarda los binds solo).
"""
import json
import re

from . import config, db

PLAN_KEY = "binds_plan"
STEAM64 = 76561197960265728


def _kv_block(text, name):
    """Pares "clave" "valor" del bloque «name» de un .vcfg (KeyValues sencillo)."""
    m = re.search(r'"%s"\s*\{' % re.escape(name), text)
    if not m:
        return {}
    i, depth, start = m.end(), 1, m.end()
    while i < len(text) and depth:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    body = text[start:i - 1]
    out = {}
    for k, v in re.findall(r'"((?:[^"\\]|\\.)*)"\s+"((?:[^"\\]|\\.)*)"', body):
        out[k] = v.replace('\\"', '"')
    return out


def defaults():
    gd = config.cs2_game_dir()
    if not gd:
        return {}
    try:
        return _kv_block((gd / "cfg" / "user_keys_default.vcfg").read_text(encoding="utf-8", errors="replace"), "bindings")
    except OSError:
        return {}


def _user_file(steamid):
    try:
        acc = int(steamid) - STEAM64
    except (TypeError, ValueError):
        return None
    sp = config.steam_path()
    if not sp or acc <= 0:
        return None
    f = sp / "userdata" / str(acc) / "730" / "local" / "cfg" / "cs2_user_keys_0_slot0.vcfg"
    return f if f.is_file() else None


def current(steamid):
    """Tus binds cambiados respecto a los de por defecto ({tecla: comando}; «<unbound>» = tecla vaciada)."""
    f = _user_file(steamid)
    if not f:
        return None
    try:
        return _kv_block(f.read_text(encoding="utf-8", errors="replace"), "bindings")
    except OSError:
        return None


def plan():
    try:
        p = json.loads(db.get_setting(PLAN_KEY) or "{}")
    except ValueError:
        p = {}
    return {"binds": p.get("binds") or {}, "notes": p.get("notes") or {}}


def save_plan(binds, notes=None):
    clean = {}
    for k, v in (binds or {}).items():
        k, v = str(k)[:24], str(v)[:400]
        if k and re.fullmatch(r"[\w`'\-=\[\]\\;,./]+", k):
            clean[k] = v
    db.set_setting(PLAN_KEY, json.dumps({"binds": clean, "notes": {k: str(v)[:80] for k, v in (notes or {}).items() if k in clean}}))
    return plan()


def state(steamid):
    cur = current(steamid)
    return {"defaults": defaults(), "current": cur, "found": cur is not None, "plan": plan()}
