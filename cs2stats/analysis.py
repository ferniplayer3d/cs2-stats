"""Análisis de tus partidas: mejores momentos, informe post-partida, granadas, mapas y vetos,
previsión de Premier, compañeros frecuentes y aviso de descanso (tilt).

Todo sale de lo que ya guarda la app: la tabla matches (todas las partidas, también las de csstats),
rounds y match_players (partidas con demo) y match_spatial (bajas con su tick, granadas, puntería).
"""
import json
import math
import statistics
import threading
from collections import defaultdict
from datetime import datetime, timedelta

from . import db

TICKRATE = 64
TRADE_TICKS = 5 * TICKRATE


def _demo_rows(where="1=1", args=()):
    rows = db.q(f"""SELECT m.id, m.map, m.mode, m.my_steamid, m.played_at, m.result, m.my_score, m.enemy_score,
                           m.rating, s.version AS sver FROM matches m JOIN match_spatial s ON s.match_id = m.id
                    WHERE {where} ORDER BY m.played_at DESC""", args)
    return db.with_spatial(rows)


def _rounds_of(ids):
    out = defaultdict(dict)
    if ids:
        for r in db.q(f"SELECT * FROM rounds WHERE match_id IN ({','.join(str(int(i)) for i in ids)})"):
            out[r["match_id"]][r["num"]] = r
    return out


def _pct(a, b, nd=1):
    return round(100 * a / b, nd) if b else None


# ================================================================ Clutches y tradeos de una partida
def _round_facts(d, me, rinfo):
    """Por ronda: tus bajas, clutch (1vX) y si tu muerte fue intercambiada."""
    kills = sorted((k for k in d.get("kills", []) if not k.get("tk")), key=lambda k: k["t"])
    by_round = defaultdict(list)
    for k in kills:
        by_round[k["r"]].append(k)
    roster = defaultdict(lambda: defaultdict(set))
    for p in d.get("positions", []):
        if p.get("s"):
            roster[p["r"]][p["s"]].add(p["p"])
    for k in kills:
        if k.get("a") and k.get("as_"):
            roster[k["r"]][k["as_"]].add(k["a"])
        if k.get("v") and k.get("vs"):
            roster[k["r"]][k["vs"]].add(k["v"])
    out = {}
    for rn, ks in by_round.items():
        ri = rinfo.get(rn) or {}
        side = ri.get("my_side") or next((s for s, ps in roster[rn].items() if me in ps), None)
        mine = [k for k in ks if k.get("a") == me]
        f = {"kills": mine, "side": side, "won": bool(ri.get("won")), "damage": ri.get("damage"),
             "clutch": None, "clutch_t": None, "death": None, "traded": None, "opening": None}
        if ks and (ks[0].get("a") == me or ks[0].get("v") == me):
            f["opening"] = ks[0].get("a") == me
        for i, k in enumerate(ks):
            if k.get("v") == me:
                f["death"] = k
                killer = k.get("a")
                f["traded"] = bool(killer) and any(x.get("v") == killer and x["t"] - k["t"] <= TRADE_TICKS for x in ks[i + 1:])
        if side:
            en = "CT" if side == "T" else "T"
            alive = {s: set(ps) for s, ps in roster[rn].items()}
            for k in ks:
                for s in alive.values():
                    s.discard(k.get("v"))
                mine_alive, them = alive.get(side, set()), alive.get(en, set())
                if mine_alive == {me} and them and len(roster[rn].get(side, ())) > 1:
                    f["clutch"], f["clutch_t"] = len(them), k["t"]
                    break
        out[rn] = f
    return out


# ================================================================ Mejores momentos
def _moment(m, rn, f):
    ks, tags, score = f["kills"], [], 0
    n = len(ks)
    if n >= 5:
        tags.append(("ace", "ACE")); score = 100
    elif n == 4:
        tags.append(("4k", "4 bajas")); score = 80
    elif n == 3:
        tags.append(("3k", "3 bajas")); score = 55
    if n >= 3 and ks[-1]["t"] - ks[0]["t"] <= 6 * TICKRATE:
        tags.append(("fast", f"en {max(1, round((ks[-1]['t'] - ks[0]['t']) / TICKRATE))} s")); score += 10
    if f["clutch"] and f["won"]:
        tags.append(("clutch", f"1v{f['clutch']} ganado")); score = max(score, 45 + 12 * f["clutch"]) + (10 if n >= 3 else 0)
    if (f["damage"] or 0) >= 300 and n < 4:
        tags.append(("dmg", f"{f['damage']} de daño")); score = max(score, 42) + 5
    hs = sum(1 for k in ks if k.get("hs"))
    if n >= 3 and hs == n:
        tags.append(("hs", "todas a la cabeza")); score += 8
    if not tags or score < 40:
        return None
    t0 = min([k["t"] for k in ks] + ([f["clutch_t"]] if f["clutch_t"] else []))
    return {"match_id": m["id"], "map": m["map"], "played_at": m["played_at"], "round": rn, "side": f["side"],
            "won": f["won"], "kills": n, "hs": hs, "damage": f["damage"], "score": score,
            "type": tags[0][0], "tags": [t[1] for t in tags], "kinds": [t[0] for t in tags],
            "weapons": [k.get("w") for k in ks], "tick": max(0, t0 - 4 * TICKRATE),
            "result": m["result"], "score_line": f"{m['my_score']}–{m['enemy_score']}"}


def highlights(where="1=1", args=(), limit=80):
    ms = _demo_rows(where, args)
    rinfo = _rounds_of([m["id"] for m in ms])
    out = []
    for m in ms:
        d = m["data"]
        for rn, f in _round_facts(d, m["my_steamid"], rinfo[m["id"]]).items():
            h = _moment(m, rn, f)
            if h:
                out.append(h)
    out.sort(key=lambda h: -h["score"])   # estable: a igual puntuación, la más reciente primero
    counts = defaultdict(int)
    for h in out:
        for k in h["kinds"]:
            counts[k] += 1
    return {"matches": len(ms), "items": out[:limit], "counts": dict(counts)}


# ================================================================ Informe post-partida
def _avg_matches(before, n=30):
    rows = db.q("""SELECT rating, kills, deaths, damage, rounds, hs_kills, kast_rounds, opening_kills, opening_deaths
                   FROM matches WHERE status='finished' AND played_at < ? ORDER BY played_at DESC LIMIT ?""", (before, n))
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None
    k = sum(r["kills"] or 0 for r in rows); de = sum(r["deaths"] or 0 for r in rows)
    dm = [r for r in rows if r["damage"] is not None and r["rounds"]]
    hs = [r for r in rows if r["hs_kills"] is not None and r["kills"]]
    ka = [r for r in rows if r["kast_rounds"] is not None and r["rounds"]]
    return {"n": len(rows), "rating": mean([r["rating"] for r in rows]), "kd": k / de if de else None,
            "adr": sum(r["damage"] for r in dm) / sum(r["rounds"] for r in dm) if dm else None,
            "hs": 100 * sum(r["hs_kills"] for r in hs) / sum(r["kills"] for r in hs) if hs else None,
            "kast": 100 * sum(r["kast_rounds"] for r in ka) / sum(r["rounds"] for r in ka) if ka else None}


def _my_aim_avg(exclude_id):
    vals = defaultdict(list)
    for m in _demo_rows("m.id != ?", (exclude_id,)):
        a = (m["data"].get("aim") or {}).get(m["my_steamid"])
        if a:
            for k in ("acc", "first_acc", "still", "hs_hits", "xhair"):
                if a.get(k) is not None:
                    vals[k].append(a[k])
    return {k: statistics.mean(v) for k, v in vals.items() if v}


def postmatch(mid=None):
    demos = db.with_spatial(db.q("""SELECT m.id, m.map, m.played_at, m.result, m.my_score, m.enemy_score, s.version AS sver
                    FROM matches m JOIN match_spatial s ON s.match_id = m.id ORDER BY m.played_at DESC"""))
    if not demos:
        return {"ok": False, "matches": []}
    if not mid or not any(x["id"] == mid for x in demos):
        mid = demos[0]["id"]
    m = db.q1("SELECT * FROM matches WHERE id=?", (mid,))
    d, me = next(x["data"] for x in demos if x["id"] == mid), m["my_steamid"]
    rounds = _rounds_of([mid])[mid]
    facts = _round_facts(d, me, rounds)
    avg = _avg_matches(m["played_at"])
    n_r = m["rounds"] or len(rounds) or 1
    cur = {"rating": m["rating"], "kd": m["kills"] / m["deaths"] if m["deaths"] else float(m["kills"] or 0),
           "adr": m["damage"] / n_r if m["damage"] is not None else None,
           "hs": _pct(m["hs_kills"] or 0, m["kills"]) if m["hs_kills"] is not None else None,
           "kast": _pct(m["kast_rounds"], n_r) if m["kast_rounds"] is not None else None}
    labels = {"rating": ("Rating", 2), "kd": ("K/D", 2), "adr": ("ADR", 1), "hs": ("HS %", 1), "kast": ("KAST %", 1)}
    compare = [{"key": k, "label": labels[k][0], "dec": labels[k][1], "value": cur[k], "avg": avg.get(k),
                "delta": (cur[k] - avg[k]) if cur[k] is not None and avg.get(k) is not None else None} for k in labels]

    good, bad = [], []   # (peso, texto); solo se usan si la partida no tiene repetición (informe.py)
    econ = []            # economía: también entra en el informe nuevo
    # --- Muertes sin intercambio
    deaths = [(rn, f) for rn, f in facts.items() if f["death"]]
    untraded = [rn for rn, f in deaths if not f["traded"]]
    if len(deaths) >= 4 and len(untraded) / len(deaths) >= 0.6:
        bad.append((len(untraded) * 2, f"Moriste {len(untraded)} veces sin que nadie te intercambiara "
                    f"(rondas {', '.join(map(str, sorted(untraded)[:6]))}{'…' if len(untraded) > 6 else ''}). "
                    "Juega más cerca de un compañero o espera a que te apoyen antes de asomarte."))
    elif deaths and len(untraded) / len(deaths) <= 0.35:
        good.append((4, f"Casi siempre moriste con apoyo: {len(deaths) - len(untraded)} de {len(deaths)} muertes fueron intercambiadas."))
    # --- Duelos iniciales
    ow = sum(1 for f in facts.values() if f["opening"] is True)
    ol = sum(1 for f in facts.values() if f["opening"] is False)
    if ol >= 3 and ol > ow * 1.5:
        bad.append((ol * 2, f"Perdiste {ol} de {ow + ol} duelos iniciales. Si eres el primero en caer, tu equipo juega 4 contra 5: "
                    "busca el primer contacto con una flash o deja que entre otro."))
    elif ow >= 3 and ow >= ol * 2:
        good.append((ow * 2, f"Ganaste {ow} de {ow + ol} duelos iniciales: abriste muchas rondas."))
    # --- Economía: tú sin comprar mientras el equipo compra
    desync = [r["num"] for r in rounds.values() if (r.get("team_equip") or 0) >= 3500 and (r.get("my_equip") or 0) < 2000
              and r["num"] not in (1, 13)]
    if len(desync) >= 2:
        econ.append({"cat": "economia", "sev": 1 + len(desync) * 0.8, "title": "Compra desacompasada",
                     "text": f"En {len(desync)} rondas tu equipo compró completo y tú no (rondas {', '.join(map(str, desync[:6]))}).",
                     "tip": "Comprad juntos: un jugador sin rifle pesa mucho.", "ref": None, "rounds": [{"n": n, "t": None} for n in desync[:8]]})
        bad.append((len(desync) * 3, f"En {len(desync)} rondas tu equipo compró completo y tú no "
                    f"(rondas {', '.join(map(str, desync[:6]))}). Comprad juntos: un jugador sin rifle pesa mucho."))
    force_me = [r["num"] for r in rounds.values() if (r.get("team_equip") or 99999) < 1500 and (r.get("my_equip") or 0) >= 3500
                and r["num"] not in (1, 13)]
    if len(force_me) >= 2:
        econ.append({"cat": "economia", "sev": 1 + len(force_me) * 0.6, "title": "Compraste solo",
                     "text": f"Compraste fuerte en {len(force_me)} rondas en las que tu equipo ahorraba (rondas {', '.join(map(str, force_me[:6]))}).",
                     "tip": "Ese dinero rinde más en la ronda siguiente, comprando con todos.", "ref": None, "rounds": [{"n": n, "t": None} for n in force_me[:8]]})
        bad.append((len(force_me) * 2, f"Compraste fuerte en {len(force_me)} rondas en las que tu equipo ahorraba (rondas "
                    f"{', '.join(map(str, force_me[:6]))}). Ese dinero rinde más en la ronda siguiente con todos."))
    # --- Puntería frente a tu media
    aim, aavg = (d.get("aim") or {}).get(me) or {}, _my_aim_avg(mid)
    if aim.get("first_acc") is not None and aavg.get("first_acc") is not None:
        diff = aim["first_acc"] - aavg["first_acc"]
        if diff <= -5:
            bad.append((int(-diff), f"Tu primera bala acertó el {aim['first_acc']:.0f} % (tu media es {aavg['first_acc']:.0f} %). "
                        "Calienta unos minutos antes y prioriza el primer disparo, no la ráfaga."))
        elif diff >= 5:
            good.append((int(diff), f"Primera bala muy fina: {aim['first_acc']:.0f} % (tu media es {aavg['first_acc']:.0f} %)."))
    if aim.get("still") is not None and aim["still"] < 55:
        bad.append((int(60 - aim["still"]), f"Solo el {aim['still']:.0f} % de tus primeras balas fueron estando quieto. "
                    "Haz counter-strafe (suelta y pulsa la tecla contraria) antes de disparar."))
    # --- Granadas
    mine_u = [u for u in d.get("utility", []) if u.get("p") == me]
    fl = [u for u in mine_u if u["k"] == "flash"]
    team_bl = sum(u.get("tm") or 0 for u in fl)
    en_bl = sum(u.get("en") or 0 for u in fl)
    if team_bl >= 3:
        bad.append((team_bl * 2, f"Cegaste a tus compañeros {team_bl} veces con tus flashes. Avisa antes de lanzarlas o tíralas por encima de ellos."))
    if fl and en_bl >= max(4, len(fl)):
        good.append((en_bl, f"Tus {len(fl)} flashes cegaron a {en_bl} rivales."))
    if len(mine_u) <= 3 and n_r >= 16:
        bad.append((6, f"Solo lanzaste {len(mine_u)} granadas en {n_r} rondas. Compra al menos una flash o un humo cuando tengas rifle."))
    # --- Bajas y rondas
    multi = sum(1 for f in facts.values() if len(f["kills"]) >= 3)
    if multi:
        good.append((multi * 5, f"{multi} {'ronda' if multi == 1 else 'rondas'} con 3 o más bajas."))
    clutches = [(rn, f["clutch"]) for rn, f in facts.items() if f["clutch"] and f["won"]]
    if clutches:
        good.append((sum(c for _, c in clutches) * 5, "Clutch ganado: " + ", ".join(f"1v{c} en la ronda {rn}" for rn, c in clutches) + "."))
    side_w = defaultdict(lambda: [0, 0])
    for r in rounds.values():
        if r.get("my_side"):
            side_w[r["my_side"]][0 if r["won"] else 1] += 1
    sides = {s: {"won": v[0], "lost": v[1]} for s, v in side_w.items()}
    if "T" in sides and "CT" in sides:
        t, c = sides["T"], sides["CT"]
        if t["won"] + 3 <= c["won"]:
            bad.append((c["won"] - t["won"], f"Como T ganaste {t['won']} rondas y como CT {c['won']}: el ataque es lo que más hay que trabajar en {(m['map'] or '').replace('de_', '').title()}."))
        elif c["won"] + 3 <= t["won"]:
            bad.append((t["won"] - c["won"], f"Como CT ganaste {c['won']} rondas y como T {t['won']}: revisa tus posiciones defensivas en {(m['map'] or '').replace('de_', '').title()}."))
    for c in compare:
        if c["delta"] is not None and c["key"] in ("rating", "adr") and c["avg"]:
            rel = c["delta"] / c["avg"]
            if rel >= 0.15:
                good.append((int(rel * 40), f"{c['label']} de {c['value']:.{c['dec']}f}, un {rel * 100:.0f} % por encima de tu media."))
    good.sort(key=lambda x: -x[0]); bad.sort(key=lambda x: -x[0])

    moments = [h for h in (_moment({"id": mid, "map": m["map"], "played_at": m["played_at"], "result": m["result"],
                                    "my_score": m["my_score"], "enemy_score": m["enemy_score"]}, rn, f)
                           for rn, f in facts.items()) if h]
    moments.sort(key=lambda h: -h["score"])
    timeline = [{"n": rn, "won": bool(r["won"]), "side": r.get("my_side"), "kills": len((facts.get(rn) or {}).get("kills", [])),
                 "died": bool(r.get("died")), "damage": r.get("damage")} for rn, r in sorted(rounds.items())]
    try:   # informe al estilo de Leetify/Scope/Refrag: métricas frente a tu media, la partida y tu nivel
        from . import informe
        rep = informe.report(mid, m["played_at"], m.get("premier_new"))
        if rep and econ:
            rep["bad"] = informe._pick(sorted(rep["bad"] + econ, key=lambda x: -x["sev"]), 4)
    except Exception as e:
        import traceback
        traceback.print_exc()
        rep = None
    try:   # probabilidad de ganar cada ronda en cada momento y rating 3.0 desglosado
        from . import winprob
        wp = winprob.report(mid)
    except Exception as e:
        print("[post-partida] probabilidad:", e)
        wp = None
    return {"ok": True, "match": m, "compare": compare, "avg_n": avg["n"], "good": [t for _, t in good[:4]], "winprob": wp,
            "report": rep,
            "bad": [t for _, t in bad[:3]], "moments": moments[:3], "timeline": timeline, "sides": sides,
            "aim": aim, "aim_avg": aavg, "utility": {"thrown": len(mine_u), "flash": len(fl), "enemies_blinded": en_bl,
                                                      "team_blinded": team_bl},
            "matches": [{k: v for k, v in x.items() if k not in ("data", "sver")} for x in demos]}


def tip_line(mid):
    """Primer consejo del informe (para el aviso de Windows)."""
    try:
        r = postmatch(mid)
        rep = r.get("report")
        if rep and (rep["bad"] or rep["good"]):
            x = (rep["bad"] or rep["good"])[0]
            return f"{x['title']}: {x['text']}"
        return r["bad"][0] if r.get("bad") else (r["good"][0] if r.get("good") else None)
    except Exception:
        return None


# ================================================================ Granadas
def grenades(where="1=1", args=()):
    ms = _demo_rows(where, args)
    me_tot = defaultdict(float)
    others = defaultdict(float)
    other_players = 0
    per_match, per_side = [], defaultdict(lambda: defaultdict(float))
    for m in ms:
        d, me = m["data"], m["my_steamid"]
        util = d.get("utility", [])
        players = {u["p"] for u in util} | set((d.get("players") or {}).keys())
        players.discard(me)
        other_players += max(1, len(players))
        row = defaultdict(float)
        for u in util:
            tgt = row if u.get("p") == me else others
            k = u["k"]
            tgt[k] += 1
            if k == "flash":
                tgt["en"] += u.get("en") or 0; tgt["tm"] += u.get("tm") or 0; tgt["bs"] += u.get("bs") or 0
                tgt["useful"] += 1 if (u.get("en") or 0) > 0 else 0
            elif k in ("he", "molotov"):
                tgt[k + "_dmg"] += u.get("dmg") or 0
            if u.get("p") == me and u.get("s"):
                per_side[u["s"]][k] += 1
                if k == "flash":
                    per_side[u["s"]]["en"] += u.get("en") or 0
        for k, v in row.items():
            me_tot[k] += v
        rounds = db.q1("SELECT rounds FROM matches WHERE id=?", (m["id"],))["rounds"] or 0
        per_match.append({"id": m["id"], "map": m["map"], "played_at": m["played_at"], "result": m["result"], "rounds": rounds,
                          **{k: round(v, 1) for k, v in row.items()}})
    n = len(ms)

    def block(t, div):
        fl = t["flash"]
        return {"smoke": t["smoke"] / div, "flash": fl / div, "he": t["he"] / div, "molotov": t["molotov"] / div,
                "enemies_blinded": t["en"] / div, "team_blinded": t["tm"] / div, "blind_s": t["bs"] / div,
                "per_flash": t["en"] / fl if fl else None, "useful_pct": _pct(t["useful"], fl),
                "he_dmg": t["he_dmg"] / div, "he_avg": t["he_dmg"] / t["he"] if t["he"] else None,
                "molo_dmg": t["molotov_dmg"] / div, "molo_avg": t["molotov_dmg"] / t["molotov"] if t["molotov"] else None,
                "util_dmg": (t["he_dmg"] + t["molotov_dmg"]) / div,
                "total": (t["smoke"] + t["flash"] + t["he"] + t["molotov"]) / div}
    if not n:
        return {"matches": 0}
    me_b, ot_b = block(me_tot, n), block(others, other_players)
    tips = []
    if me_b["per_flash"] is not None and ot_b["per_flash"] and me_b["per_flash"] < ot_b["per_flash"] * 0.8:
        tips.append("Tus flashes ciegan a menos rivales que las del resto: lánzalas rebotando o por encima de la esquina para que exploten antes de que te vean.")
    if me_b["team_blinded"] > max(0.6, ot_b["team_blinded"] * 1.3):
        tips.append("Ciegas a tus compañeros más que la media: avisa «flash» antes de lanzarla.")
    if me_b["total"] < ot_b["total"] * 0.8:
        tips.append("Lanzas menos granadas que los demás jugadores de tus partidas: incluye utilidad en tus compras.")
    if me_b["he_avg"] is not None and ot_b["he_avg"] and me_b["he_avg"] < ot_b["he_avg"] * 0.7:
        tips.append("Tus HE hacen poco daño: úsalas sobre grupos de rivales que ya hayan recibido daño.")
    if not tips:
        tips.append("Vas a la par o mejor que el resto en granadas. Sigue así y prueba a combinarlas con un compañero (flash + entrada).")
    return {"matches": n, "me": me_b, "others": ot_b, "per_match": per_match[:30], "tips": tips,
            "sides": {s: dict(v) for s, v in per_side.items()}}


# ================================================================ Mapas y vetos
def maps_veto(mode=None):
    w, a = ["status='finished'", "map IS NOT NULL"], []
    if mode:
        w.append("mode=?"); a.append(mode)
    rows = db.q(f"""SELECT id, map, result, rating, kills, deaths, played_at FROM matches WHERE {' AND '.join(w)}
                    ORDER BY played_at DESC""", a)
    if not rows:
        return {"maps": []}
    newest = datetime.fromisoformat(rows[0]["played_at"])
    pool_since = (newest - timedelta(days=120)).isoformat()
    pool = {r["map"] for r in rows if r["played_at"] >= pool_since}
    by = defaultdict(list)
    for r in rows:
        by[r["map"]].append(r)
    sides = defaultdict(lambda: {"T": [0, 0], "CT": [0, 0]})
    for r in db.q(f"""SELECT m.map, r.my_side, r.won FROM rounds r JOIN matches m ON m.id = r.match_id
                      WHERE m.status='finished' {'AND m.mode=?' if mode else ''} AND r.my_side IS NOT NULL""", a):
        sides[r["map"]][r["my_side"]][0 if r["won"] else 1] += 1
    all_w = sum(r["result"] == "W" for r in rows) / len(rows)
    out = []
    for mp, rs in by.items():
        n, wins = len(rs), sum(r["result"] == "W" for r in rs)
        rec = rs[:15]
        rt = [r["rating"] for r in rs if r["rating"] is not None]
        k, de = sum(r["kills"] or 0 for r in rs), sum(r["deaths"] or 0 for r in rs)
        # Puntuación con prudencia: pocas partidas tiran hacia tu % de victorias general
        bayes = (wins + 6 * all_w) / (n + 6)
        rec_w = sum(r["result"] == "W" for r in rec) / len(rec)
        rating = sum(rt) / len(rt) if rt else None
        score = 0.55 * bayes + 0.3 * ((rec_w * len(rec) + 4 * all_w) / (len(rec) + 4)) + 0.15 * (min(max(((rating or 1) - 0.7) / 0.7, 0), 1))
        s = sides.get(mp)
        out.append({"map": mp, "n": n, "wins": wins, "winrate": _pct(wins, n), "recent_n": len(rec), "recent_wr": _pct(rec_w * len(rec), len(rec)),
                    "rating": round(rating, 2) if rating else None, "kd": round(k / de, 2) if de else None,
                    "last": rs[0]["played_at"], "in_pool": mp in pool, "score": round(score * 100, 1),
                    "t_wr": _pct(s["T"][0], sum(s["T"])) if s else None, "t_n": sum(s["T"]) if s else 0,
                    "ct_wr": _pct(s["CT"][0], sum(s["CT"])) if s else None, "ct_n": sum(s["CT"]) if s else 0})
    out.sort(key=lambda x: -x["score"])
    act = [x for x in out if x["in_pool"] and x["n"] >= 3]
    pick = [x["map"] for x in act[:2]]
    ban = [x["map"] for x in act[-2:]] if len(act) >= 4 else []
    for x in out:
        x["advice"] = "elegir" if x["map"] in pick else "banear" if x["map"] in ban else None
    return {"maps": out, "pick": pick, "ban": ban, "overall_wr": round(all_w * 100, 1), "pool_days": 120}


# ================================================================ Previsión de Premier
def premier_forecast():
    rows = db.q("""SELECT played_at, premier_new FROM matches WHERE mode='premier' AND premier_new IS NOT NULL
                   AND status='finished' ORDER BY played_at""")
    if len(rows) < 6:
        return {"ok": False, "n": len(rows)}
    last = rows[-30:]
    ys = [r["premier_new"] for r in last]
    xs = list(range(len(ys)))
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0
    icpt = my - slope * mx
    resid = statistics.pstdev([y - (icpt + slope * x) for x, y in zip(xs, ys)]) if len(ys) > 2 else 0
    now = datetime.fromisoformat(rows[-1]["played_at"])
    recent = [r for r in rows if datetime.fromisoformat(r["played_at"]) >= now - timedelta(days=28)]
    per_week = round(len(recent) / 4, 1)
    cur = ys[-1]
    fit_now = icpt + slope * xs[-1]
    proj = []
    for k in range(1, 21):
        v = cur + slope * k
        band = resid * math.sqrt(1 + k / 10)
        proj.append({"k": k, "v": round(v), "lo": round(v - band), "hi": round(v + band)})
    week = round(cur + slope * per_week) if per_week else None
    next_tier = (int(cur) // 5000 + 1) * 5000
    to_tier = math.ceil((next_tier - cur) / slope) if slope > 0.5 else None
    best = max(r["premier_new"] for r in rows)
    return {"ok": True, "current": cur, "slope": round(slope, 1), "per_week": per_week, "week": week,
            "in10": round(cur + slope * 10), "resid": round(resid), "fit_now": round(fit_now),
            "history": [{"at": r["played_at"], "v": r["premier_new"]} for r in rows[-40:]], "projection": proj,
            "next_tier": next_tier, "to_tier": to_tier, "best": best, "n": len(last)}


# ================================================================ Compañeros frecuentes
def teammates(where="1=1", args=(), my_ids=()):
    rows = db.q(f"""SELECT p.steamid, p.name, p.rating prating, m.id, m.result, m.rating myr, m.played_at
                    FROM match_players p JOIN matches m ON m.id = p.match_id
                    WHERE p.my_team = 1 AND p.is_me = 0 AND m.id IN (SELECT id FROM matches WHERE {where})
                    ORDER BY m.played_at DESC""", args)
    ex = set(my_ids)
    by = defaultdict(list)
    for r in rows:
        if r["steamid"] not in ex:
            by[r["steamid"]].append(r)
    total = db.q1(f"""SELECT COUNT(DISTINCT match_id) n FROM match_players
                      WHERE match_id IN (SELECT id FROM matches WHERE {where})""", args)["n"]
    base = db.q1(f"""SELECT AVG(rating) r, AVG(result='W') w FROM matches WHERE id IN
                     (SELECT DISTINCT match_id FROM match_players) AND id IN (SELECT id FROM matches WHERE {where})""", args)
    out = []
    for sid, rs in by.items():
        n, w = len(rs), sum(r["result"] == "W" for r in rs)
        pr = [r["prating"] for r in rs if r["prating"] is not None]
        mr = [r["myr"] for r in rs if r["myr"] is not None]
        out.append({"steamid": sid, "name": rs[0]["name"], "n": n, "wins": w, "winrate": _pct(w, n),
                    "their_rating": round(statistics.mean(pr), 2) if pr else None,
                    "my_rating": round(statistics.mean(mr), 2) if mr else None, "last": rs[0]["played_at"]})
    out.sort(key=lambda x: (-x["n"], -(x["winrate"] or 0)))
    return {"matches": total, "players": out[:40], "base_wr": _pct(base["w"] or 0, 1) if base and base["w"] is not None else None,
            "base_rating": round(base["r"], 2) if base and base["r"] else None}


# ================================================================ Aviso de descanso (tilt)
SESSION_GAP_MIN = 100


def tilt_settings():
    return {"enabled": db.get_setting("tilt_enabled", "1") == "1", "losses": int(db.get_setting("tilt_losses", "3")),
            "drop": int(db.get_setting("tilt_drop", "400"))}


def tilt_state():
    st = tilt_settings()
    rows = db.q("""SELECT id, played_at, result, rating, premier_old, premier_new FROM matches
                   WHERE status='finished' AND played_at IS NOT NULL ORDER BY played_at DESC LIMIT 30""")
    sess = []
    for r in rows:
        if sess and (datetime.fromisoformat(sess[-1]["played_at"]) - datetime.fromisoformat(r["played_at"])).total_seconds() / 60 > SESSION_GAP_MIN:
            break
        sess.append(r)
    active_session = bool(rows) and (datetime.now() - datetime.fromisoformat(rows[0]["played_at"])).total_seconds() < 3 * 3600
    streak = 0
    for r in sess:
        if r["result"] == "L":
            streak += 1
        else:
            break
    drop = sum((r["premier_new"] - r["premier_old"]) for r in sess if r["premier_new"] and r["premier_old"])
    rt = [r["rating"] for r in sess[:3] if r["rating"] is not None]
    reasons = []
    if streak >= st["losses"]:
        reasons.append(f"Llevas {streak} derrotas seguidas")
    if drop <= -st["drop"]:
        reasons.append(f"has perdido {abs(drop):,} puntos de Premier en esta sesión".replace(",", "."))
    if len(rt) == 3 and statistics.mean(rt) < 0.8 and len(sess) >= 3:
        reasons.append(f"tu rating medio en las 3 últimas es {statistics.mean(rt):.2f}".replace(".", ","))
    return {**st, "session_matches": len(sess), "streak": streak, "premier_delta": drop, "active": active_session,
            "tilt": bool(reasons) and active_session, "reasons": reasons,
            "session_start": sess[-1]["played_at"] if sess else None, "last_id": rows[0]["id"] if rows else None}


def tilt_check_async():
    def run():
        try:
            s = tilt_state()
            if not s["enabled"] or not s["tilt"]:
                return
            key = f"{s['session_start']}|{s['streak']}|{len(s['reasons'])}"
            if db.get_setting("tilt_notified") == key:
                return
            db.set_setting("tilt_notified", key)
            from . import utils_extra
            txt = "; ".join(s["reasons"])
            utils_extra.notify("¿Un descanso? · CS2 STATS",
                               txt[0].upper() + txt[1:] + ". Levántate 10–15 minutos, bebe agua y vuelve con la cabeza fría.")
        except Exception as e:
            print("[tilt]", e)
    threading.Thread(target=run, daemon=True, name="tilt").start()
