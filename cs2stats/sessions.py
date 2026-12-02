"""Sesiones de juego: cómo rindes según cuántas partidas llevas, la hora, el día y las rachas.

Una sesión son partidas seguidas con menos de SESSION_GAP minutos entre el inicio de una y el de la siguiente.
La posición en la sesión se calcula con TODAS tus partidas (cansarte no depende del modo); los filtros de la
página solo eligen qué partidas entran en las estadísticas.
"""
from datetime import datetime

from . import db

SESSION_GAP = 100          # minutos
MIN_RELIABLE = 8           # partidas mínimas para dar un dato por bueno
DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _stats(rows):
    n = len(rows)
    if not n:
        return {"n": 0, "winrate": None, "rating": None, "kd": None, "adr": None, "w": 0, "l": 0}
    w = sum(r["result"] == "W" for r in rows)
    l = sum(r["result"] == "L" for r in rows)
    k, d = sum(r["kills"] or 0 for r in rows), sum(r["deaths"] or 0 for r in rows)
    rt = [r["rating"] for r in rows if r["rating"] is not None]
    dm = [(r["damage"], r["rounds"]) for r in rows if r["damage"] is not None and r["rounds"]]
    return {"n": n, "w": w, "l": l, "winrate": round(100 * w / n, 1),
            "rating": round(sum(rt) / len(rt), 2) if rt else None,
            "kd": round(k / d, 2) if d else None,
            "adr": round(sum(a for a, _ in dm) / sum(b for _, b in dm), 1) if dm else None}


def analyze(where, args):
    allm = db.q("""SELECT id, played_at, result, rating, kills, deaths, damage, rounds, mode, map,
                          premier_old, premier_new FROM matches WHERE status='finished' AND played_at IS NOT NULL
                   ORDER BY played_at""")
    keep = {r["id"] for r in db.q(f"SELECT id FROM matches WHERE {where}", args)}

    # --- Sesiones (sobre todas las partidas) ---
    sessions, cur, prev_t = [], [], None
    for m in allm:
        t = datetime.fromisoformat(m["played_at"])
        if prev_t is None or (t - prev_t).total_seconds() / 60 > SESSION_GAP:
            cur = []
            sessions.append(cur)
        m["_t"], m["_pos"] = t, len(cur) + 1
        cur.append(m)
        prev_t = t
    for s in sessions:
        for i, m in enumerate(s):
            m["_prev"] = s[i - 1] if i else None
            m["_prev2"] = s[i - 2] if i > 1 else None

    rows = [m for m in allm if m["id"] in keep]
    if not rows:
        return {"n": 0}

    # --- Rendimiento por número de partida dentro de la sesión ---
    by_pos = []
    for p in range(1, 7):
        sel = [m for m in rows if (m["_pos"] == p if p < 6 else m["_pos"] >= 6)]
        by_pos.append({"pos": p, "label": f"{p}.ª" if p < 6 else "6.ª o más", **_stats(sel)})
    advice = _advice(by_pos)

    # --- Hora del día y día de la semana ---
    by_hour = [{"hour": h, **_stats([m for m in rows if m["_t"].hour == h])} for h in range(24)]
    by_day = [{"day": i, "label": DAYS[i], **_stats([m for m in rows if m["_t"].weekday() == i])} for i in range(7)]
    blocks = [("Mañana", 6, 14), ("Tarde", 14, 20), ("Noche", 20, 24), ("Madrugada", 0, 6)]
    by_block = [{"label": lb, "range": f"{a:02d}–{b % 24:02d} h", **_stats([m for m in rows if a <= m["_t"].hour < b])}
                for lb, a, b in blocks]

    # --- Después de ganar / perder (siguiente partida de la misma sesión) ---
    after = {
        "win": _stats([m for m in rows if m["_prev"] and m["_prev"]["result"] == "W"]),
        "loss": _stats([m for m in rows if m["_prev"] and m["_prev"]["result"] == "L"]),
        "loss2": _stats([m for m in rows if m["_prev"] and m["_prev2"] and m["_prev"]["result"] == "L"
                         and m["_prev2"]["result"] == "L"]),
        "first": _stats([m for m in rows if m["_pos"] == 1]),
    }

    # --- Rachas (en las partidas filtradas, por orden) ---
    streaks = _streaks(rows)

    # --- Resumen de sesiones (las que tienen alguna partida filtrada) ---
    sess = []
    for s in sessions:
        mine = [m for m in s if m["id"] in keep]
        if not mine:
            continue
        st = _stats(mine)
        prem = [m for m in s if m["premier_new"] is not None]
        delta = None
        if prem and prem[0]["premier_old"] and prem[-1]["premier_new"]:
            delta = prem[-1]["premier_new"] - prem[0]["premier_old"]
        sess.append({"start": s[0]["played_at"], "end": s[-1]["played_at"], "matches": len(s), "counted": len(mine),
                     "premier_delta": delta, **st})
    lens = [x["matches"] for x in sess]
    summary = {
        "sessions": len(sess),
        "avg_len": round(sum(lens) / len(lens), 1) if lens else None,
        "longest": max(lens) if lens else None,
        "positive": round(100 * sum(x["w"] > x["l"] for x in sess) / len(sess)) if sess else None,
        "matches": len(rows),
    }
    return {"n": len(rows), "summary": summary, "by_pos": by_pos, "advice": advice, "by_hour": by_hour,
            "by_day": by_day, "by_block": by_block, "after": after, "streaks": streaks,
            "recent": list(reversed(sess[-8:])), "min_reliable": MIN_RELIABLE, "gap_min": SESSION_GAP}


def _advice(by_pos):
    ok = [p for p in by_pos if p["n"] >= MIN_RELIABLE]
    if len(ok) < 2:
        return {"text": "Aún hay pocas sesiones largas para sacar conclusiones.", "level": "info"}
    base = ok[0]
    for p in ok[1:]:
        if base["winrate"] - p["winrate"] >= 8 and (p["rating"] or 0) <= (base["rating"] or 0):
            stop = p["pos"] - 1
            return {"level": "warn", "stop_after": stop,
                    "text": f"A partir de la {p['label']} partida de una sesión tu winrate baja del "
                            f"{base['winrate']:.0f}% al {p['winrate']:.0f}% (rating {base['rating']} → {p['rating']}). "
                            f"Plantéate parar después de {stop} {'partida' if stop == 1 else 'partidas'}."}
    best = max(ok, key=lambda p: p["winrate"])
    return {"level": "good", "text": f"Aguantas bien las sesiones largas: tu mejor winrate llega en la {best['label']} "
                                     f"partida ({best['winrate']:.0f}%)."}


def _streaks(rows):
    best_w = best_l = None
    run_res, run, run_start = None, 0, None
    for m in rows:
        r = m["result"]
        if r == run_res:
            run += 1
        else:
            run_res, run, run_start = r, 1, m["played_at"]
        item = {"len": run, "from": run_start, "to": m["played_at"]}
        if r == "W" and (not best_w or run > best_w["len"]):
            best_w = item
        if r == "L" and (not best_l or run > best_l["len"]):
            best_l = item
    cur = {"result": run_res, "len": run, "from": run_start} if rows else None
    return {"current": cur, "best_win": best_w, "worst_loss": best_l}
