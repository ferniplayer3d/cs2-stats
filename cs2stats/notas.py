"""Dibujos y notas de la Replay 2D, por partida y ronda.

Cada marca guarda su tipo, el tick en que se hizo y sus datos en coordenadas del radar (0–1024, las mismas que
usa el lienzo de la Replay), así siguen en su sitio con zoom y salen igual en los clips 2D:
  pen    {pts: [[x, y], …], c, l}       trazo a mano alzada
  arrow  {a: [x, y], b: [x, y], c, l}   flecha
  circle {x, y, r, c, l}                círculo
  note   {x, y, text, c, l}             nota de texto: se ve en el mapa unos segundos alrededor de su tick
c = color, l = planta ("" o "lower", en Nuke y Vertigo). El Buscador de jugadas las usa para el filtro «Con nota».
"""
import json
import re
import time

from . import db

KINDS = ("pen", "arrow", "circle", "note")
MAX_PTS = 1500
_ok = False
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _ensure():
    global _ok
    if _ok:
        return
    db.ex("""CREATE TABLE IF NOT EXISTS replay_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, round INTEGER NOT NULL,
        kind TEXT NOT NULL, tick INTEGER, data TEXT NOT NULL, created_at REAL)""")
    db.ex("CREATE INDEX IF NOT EXISTS ix_replay_notes ON replay_notes(match_id, round)")
    _ok = True


def _num(v, lo=-200.0, hi=1224.0):
    v = float(v)
    if v != v:
        raise ValueError("nan")
    return round(max(lo, min(hi, v)), 1)


def _clean(kind, d):
    """Deja solo lo que el dibujo necesita (y con límites), venga lo que venga del navegador."""
    if kind not in KINDS or not isinstance(d, dict):
        raise ValueError("tipo no válido")
    out = {"c": d.get("c") if isinstance(d.get("c"), str) and _COLOR.match(d.get("c")) else "#c77dff",
           "l": "lower" if d.get("l") == "lower" else ""}
    if kind == "pen":
        pts = [[_num(p[0]), _num(p[1])] for p in (d.get("pts") or [])[:MAX_PTS] if isinstance(p, (list, tuple)) and len(p) >= 2]
        if len(pts) < 2:
            raise ValueError("trazo vacío")
        out["pts"] = pts
    elif kind == "arrow":
        out["a"], out["b"] = [_num(d["a"][0]), _num(d["a"][1])], [_num(d["b"][0]), _num(d["b"][1])]
    elif kind == "circle":
        out.update(x=_num(d["x"]), y=_num(d["y"]), r=_num(d["r"], 2, 700))
    else:
        text = str(d.get("text") or "").strip()[:160]
        if not text:
            raise ValueError("nota vacía")
        out.update(x=_num(d["x"]), y=_num(d["y"]), text=text)
    return out


def _row(r):
    return {"id": r["id"], "round": r["round"], "kind": r["kind"], "tick": r["tick"], "data": json.loads(r["data"])}


def for_match(mid):
    _ensure()
    return [_row(r) for r in db.q_all("SELECT * FROM replay_notes WHERE match_id=? ORDER BY round, id", (int(mid),))]


def add(mid, rnd, kind, tick, data):
    _ensure()
    d = _clean(kind, data)
    nid = db.insert("replay_notes", {"match_id": int(mid), "round": int(rnd), "kind": kind,
                                     "tick": int(tick) if tick is not None else None,
                                     "data": json.dumps(d, separators=(",", ":")), "created_at": time.time()})
    return {"id": nid, "round": int(rnd), "kind": kind, "tick": tick, "data": d}


def edit(nid, data=None, tick=None):
    _ensure()
    r = db.q_all("SELECT * FROM replay_notes WHERE id=?", (int(nid),))
    if not r:
        return None
    r = r[0]
    row = {}
    if data is not None:
        row["data"] = json.dumps(_clean(r["kind"], data), separators=(",", ":"))
    if tick is not None:
        row["tick"] = int(tick)
    if row:
        db.update("replay_notes", row, "id=?", (int(nid),))
    return _row(db.q_all("SELECT * FROM replay_notes WHERE id=?", (int(nid),))[0])


def delete(nid):
    _ensure()
    db.ex("DELETE FROM replay_notes WHERE id=?", (int(nid),))


def clear(mid, rnd, drawings_only=False):
    _ensure()
    extra = " AND kind != 'note'" if drawings_only else ""
    db.ex(f"DELETE FROM replay_notes WHERE match_id=? AND round=?{extra}", (int(mid), int(rnd)))


def by_round(mids=None):
    """{(match_id, ronda): {"n": marcas, "text": primera nota}} para el Buscador de jugadas."""
    _ensure()
    sql, args = "SELECT match_id, round, kind, data FROM replay_notes", ()
    if mids is not None:
        mids = [int(m) for m in mids]
        if not mids:
            return {}
        sql += f" WHERE match_id IN ({','.join('?' * len(mids))})"
        args = tuple(mids)
    out = {}
    for r in db.q_all(sql + " ORDER BY id", args):
        e = out.setdefault((r["match_id"], r["round"]), {"n": 0, "text": ""})
        e["n"] += 1
        if r["kind"] == "note" and not e["text"]:
            e["text"] = json.loads(r["data"]).get("text", "")
    return out


def rounds_of(mid):
    """Rondas de una partida que tienen dibujos o notas (para marcarlas en la Replay)."""
    _ensure()
    return sorted({r["round"] for r in db.q_all("SELECT DISTINCT round FROM replay_notes WHERE match_id=?", (int(mid),))})
