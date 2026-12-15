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
            for k in ("acc", "sacc", "first_acc", "still", "spray", "hs_hits", "xhair", "ttd"):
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
    if aim.get("sacc") is not None and aavg.get("sacc") is not None:
        diff = aim["sacc"] - aavg["sacc"]
        if diff <= -6:
            bad.append((int(-diff), f"Con un rival a la vista acertaste el {aim['sacc']:.0f} % de tus disparos (tu media es "
                        f"{aavg['sacc']:.0f} %). Para antes de disparar y tira ráfagas cortas."))
        elif diff >= 6:
            good.append((int(diff), f"Puntería con el rival a la vista: {aim['sacc']:.0f} % (tu media es {aavg['sacc']:.0f} %)."))
    # Counter-strafe (como Leetify): balas de rifle con un rival a la vista disparadas casi parado. En tus
    # partidas, el 10 % peor de los jugadores baja del 70 %
    if aim.get("still") is not None and (aim["still"] < 70 or (aavg.get("still") and aim["still"] < aavg["still"] - 10)):
        avg_txt = f" (tu media es {aavg['still']:.0f} %)" if aavg.get("still") else ""
        bad.append((int(max(75 - aim["still"], 4)), f"Solo el {aim['still']:.0f} % de tus balas de rifle con un rival a la vista "
                    f"salieron casi parado{avg_txt}. Haz counter-strafe (suelta y pulsa la tecla contraria) antes de disparar."))
    if aim.get("ttd") is not None and aavg.get("ttd") is not None:
        diff = aim["ttd"] - aavg["ttd"]
        if diff >= 60:
            bad.append((int(diff / 15), f"Tardaste {aim['ttd']:.0f} ms en hacer daño desde que aparecía el rival (tu media es "
                        f"{aavg['ttd']:.0f} ms). Espera los asomos con la mira ya puesta en el ángulo."))
        elif diff <= -60:
            good.append((int(-diff / 15), f"Reaccionaste rápido: {aim['ttd']:.0f} ms hasta el daño (tu media es {aavg['ttd']:.0f} ms)."))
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
# Mapas. Medido con tus 525 partidas 5v5: predecir cada partida con las anteriores, ninguna puntuación por
# mapa (ni por victorias ni por rondas, con o sin prudencia) acierta más que tu % de victorias general, y en
# Premier la diferencia entre tus mapas (47,5–53,5 % de rondas) es menor que la que daría el azar. Así que:
# - se mira el % de rondas ganadas (mucha más información que ganar o perder: un 11-13 no es un 3-13), con
#   su margen real: las rondas de una misma partida van juntas (el equipo, el rival, el día) y valen como
#   ~1/2,8 de rondas sueltas (efecto de diseño, medido en tus partidas);
# - cuánto de la diferencia de cada mapa es real se estima con todos a la vez (bayes empírico): si la
#   variación entre mapas cabe en el azar, todos se acercan a tu media;
# - solo se recomienda elegir o banear con un 80 % de seguridad; si no, se indica hacia dónde apunta.
MAP_TAU_DAYS = 365       # las partidas de hace un año cuentan la mitad… y un poco menos (e^-1)
MAP_POOL_DAYS = 120
MAP_SURE = 0.8
MODES_5V5 = ("premier", "competitive", "faceit", "unranked")


def _wilson(p, n, z=1.96):
    if not n:
        return None, None
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def _p_match(q):
    """Probabilidad de ganar una partida MR12 (primero a 13; 12-12 → prórroga MR3) con rondas de prob. q."""
    win = sum(math.comb(12 + j, j) * q ** 13 * (1 - q) ** j for j in range(12))
    tie = math.comb(24, 12) * q ** 12 * (1 - q) ** 12
    w_ot = sum(math.comb(3 + j, j) * q ** 4 * (1 - q) ** j for j in range(3))
    t_ot = math.comb(6, 3) * q ** 3 * (1 - q) ** 3
    return win + tie * (w_ot / (1 - t_ot))


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def maps_veto(mode=None):
    w, a = ["status='finished'", "map IS NOT NULL"], []
    if mode:
        w.append("mode=?"); a.append(mode)
    else:
        w.append(f"mode IN ({','.join('?' * len(MODES_5V5))})"); a += list(MODES_5V5)
    rows = db.q(f"""SELECT id, map, result, rating, kills, deaths, played_at, my_score, enemy_score FROM matches
                    WHERE {' AND '.join(w)} ORDER BY played_at DESC""", a)
    if not rows:
        return {"maps": []}
    newest = datetime.fromisoformat(rows[0]["played_at"])
    pool_since = (newest - timedelta(days=MAP_POOL_DAYS)).isoformat()
    pool = {r["map"] for r in rows if r["played_at"] >= pool_since}
    by = defaultdict(list)
    for r in rows:
        r["_w"] = math.exp(-max(0, (newest - datetime.fromisoformat(r["played_at"])).days) / MAP_TAU_DAYS)
        r["_R"] = (r["my_score"] or 0) + (r["enemy_score"] or 0)
        by[r["map"]].append(r)
    sides = defaultdict(lambda: {"T": [0, 0], "CT": [0, 0]})
    for r in db.q(f"""SELECT m.map, r.my_side, r.won FROM rounds r JOIN matches m ON m.id = r.match_id
                      WHERE {' AND '.join('m.' + x if x.startswith(('status', 'map', 'mode')) else x for x in w)}
                      AND r.my_side IS NOT NULL""", a):
        sides[r["map"]][r["my_side"]][0 if r["won"] else 1] += 1
    all_w = sum(r["result"] == "W" for r in rows) / len(rows)
    rr = [r for r in rows if r["_R"]]
    sw = sum(r["_w"] * r["_R"] for r in rr)
    pbar = sum(r["_w"] * r["my_score"] for r in rr) / sw if sw else 0.5
    # Efecto de diseño: cuánto más varía el % de rondas entre partidas que si cada ronda fuera independiente
    deff = 1.0
    if len(rr) >= 20 and 0 < pbar < 1:
        obs = statistics.mean((r["my_score"] / r["_R"] - pbar) ** 2 for r in rr)
        deff = max(1.0, obs / statistics.mean(pbar * (1 - pbar) / r["_R"] for r in rr))
    stats = {}
    for mp, rs in by.items():
        xs = [r for r in rs if r["_R"]]
        R = sum(r["_w"] * r["_R"] for r in xs)
        if not R:
            continue
        n_eff = R * R / sum(r["_w"] ** 2 * r["_R"] for r in xs) / deff     # rondas «independientes»
        p = sum(r["_w"] * r["my_score"] for r in xs) / R
        stats[mp] = {"p": p, "v": pbar * (1 - pbar) / n_eff, "n_eff": n_eff, "n": len(xs)}
    # Variación real entre mapas (método de momentos con los mapas de 5 o más partidas)
    big = [x for x in stats.values() if x["n"] >= 5]
    tau2 = max(0.0, statistics.mean((x["p"] - pbar) ** 2 - x["v"] for x in big)) if len(big) >= 3 else 0.0004
    w0 = _p_match(pbar)
    out = []
    for mp, rs in by.items():
        n, wins = len(rs), sum(r["result"] == "W" for r in rs)
        rec = rs[:15]
        rec_w = sum(r["result"] == "W" for r in rec) / len(rec)
        rt = [r["rating"] for r in rs if r["rating"] is not None]
        k, de = sum(r["kills"] or 0 for r in rs), sum(r["deaths"] or 0 for r in rs)
        rating = sum(rt) / len(rt) if rt else None
        x = stats.get(mp)
        est = p_better = win_est = lo = hi = rw = None
        lean = 0.0
        if x:
            B = tau2 / (tau2 + x["v"]) if tau2 + x["v"] else 0.0
            est = pbar + B * (x["p"] - pbar)
            sd = math.sqrt(B * x["v"])
            p_better = _phi((est - pbar) / sd) if sd > 1e-9 else 0.5
            win_est = min(0.99, max(0.01, _p_match(est) - w0 + all_w))
            lo, hi = _wilson(x["p"], x["n_eff"])
            rw = x["p"]
            # Para ordenar aunque no haya variación real medible: como si fuera de 1 punto
            B1 = max(tau2, 0.0001) / (max(tau2, 0.0001) + x["v"])
            lean = B1 * (x["p"] - pbar)
        s = sides.get(mp)
        out.append({"map": mp, "n": n, "wins": wins, "winrate": _pct(wins, n), "recent_n": len(rec),
                    "recent_wr": _pct(rec_w * len(rec), len(rec)),
                    "rounds_wr": round(100 * rw, 1) if rw is not None else None,
                    "rounds_lo": round(100 * lo, 1) if lo is not None else None,
                    "rounds_hi": round(100 * hi, 1) if hi is not None else None,
                    "est": round(100 * est, 1) if est is not None else None,
                    "p_better": round(100 * p_better) if p_better is not None else None,
                    "win_est": round(100 * win_est, 1) if win_est is not None else None,
                    "rating": round(rating, 2) if rating else None, "kd": round(k / de, 2) if de else None,
                    "last": rs[0]["played_at"], "in_pool": mp in pool, "score": round(100 * (0.5 + lean), 2),
                    "t_wr": _pct(s["T"][0], sum(s["T"])) if s else None, "t_n": sum(s["T"]) if s else 0,
                    "ct_wr": _pct(s["CT"][0], sum(s["CT"])) if s else None, "ct_n": sum(s["CT"]) if s else 0})
    out.sort(key=lambda x: -x["score"])
    act = [x for x in out if x["in_pool"] and x["n"] >= 5 and x["p_better"] is not None]
    pick = [x["map"] for x in act if x["p_better"] >= 100 * MAP_SURE][:2]
    ban = [x["map"] for x in act if x["p_better"] <= 100 * (1 - MAP_SURE)][-2:]
    lean_pick = act[0]["map"] if act and not pick else None
    lean_ban = act[-1]["map"] if len(act) >= 3 and not ban else None
    for x in out:
        x["advice"] = "elegir" if x["map"] in pick else "banear" if x["map"] in ban else \
            "tendencia" if x["map"] == lean_pick else "evitar" if x["map"] == lean_ban else None
    return {"maps": out, "pick": pick, "ban": ban, "lean_pick": lean_pick, "lean_ban": lean_ban,
            "overall_wr": round(all_w * 100, 1), "overall_rw": round(100 * pbar, 1), "deff": round(deff, 1),
            "real_sd": round(100 * math.sqrt(tau2), 1), "pool_days": MAP_POOL_DAYS, "sure": round(100 * MAP_SURE)}


# ================================================================ Previsión de Premier
# Cómo se mueve tu puntuación (medido con 232 partidas tuyas con el antes y el después): cada victoria suma
# ~+315 y cada derrota resta ~−302, casi sin importar el marcador, y el emparejamiento te pone rivales de tu
# nivel: las rachas se frenan solas. Probado con tu historial (208 momentos, a 10 partidas vista), la recta
# de las últimas partidas fallaba ±1.238 puntos, el valor esperado con tu % de victorias reciente ±1.181 y
# «te quedas igual» ±1.082: la puntuación se mueve casi como un paseo al azar. Por eso:
# - el centro es tu puntuación más una tendencia pequeña que se apaga en unas 5 partidas (±1.078);
# - lo útil es el margen y la probabilidad de llegar a la franja siguiente, que salen de simular miles de
#   rachas con tus subidas y bajadas reales, más el ruido que se ve en tu historial (partidas que no quedan
#   registradas, emparejamientos raros).
FC_PRIOR = 60            # la probabilidad de ganar se acerca a la de equilibrio como si jugaras 60 partidas más
FC_RECENT = 60           # partidas para la probabilidad de ganar
FC_DELTAS = 40           # victorias (y derrotas) para lo que sube o baja cada una
FC_TAU = 5               # partidas en las que se apaga la tendencia
FC_SIMS = 3000
FC_HORIZON = 20
FC_RESET = 1500          # un salto mayor entre dos partidas seguidas = temporada nueva o puntuación oculta
_fc_cache = {}


def _trim_mean(xs, cut=0.1):
    xs = sorted(xs)
    k = int(len(xs) * cut)
    xs = xs[k:len(xs) - k] or xs
    return sum(xs) / len(xs)


def _fc_model(rows, upto=None):
    """Lo que sube una victoria, lo que baja una derrota y la probabilidad de ganar, con las partidas hasta
    la posición upto (todas si None). rows: partidas de Premier (con o sin puntuación) en orden."""
    rs = rows if upto is None else rows[:upto + 1]
    ok = lambda r: r["premier_old"] and r["premier_new"]
    wins = [r["premier_new"] - r["premier_old"] for r in rs if ok(r) and r["result"] == "W"
            and 0 < r["premier_new"] - r["premier_old"] <= 700][-FC_DELTAS:]
    losses = [r["premier_old"] - r["premier_new"] for r in rs if ok(r) and r["result"] == "L"
              and 0 < r["premier_old"] - r["premier_new"] <= 700][-FC_DELTAS:]
    res = [r["result"] for r in rs if r["result"] in ("W", "L")][-FC_RECENT:]
    w, n = res.count("W"), len(res)
    g = _trim_mean(wins) if len(wins) >= 5 else 320.0
    l = _trim_mean(losses) if len(losses) >= 5 else 320.0
    p_eq = l / (g + l)                         # con esta probabilidad de ganar, ni subes ni bajas
    a0, b0 = w + FC_PRIOR * p_eq, n - w + FC_PRIOR * (1 - p_eq)
    return {"wins": wins or [g], "losses": losses or [l], "g": g, "l": l, "p": a0 / (a0 + b0), "p_eq": p_eq,
            "a": a0, "b": b0, "w": w, "n": n, "raw": w / n if n else None}


def _fc_steps(k):
    """Partidas «efectivas» de tendencia en k partidas (se apaga con FC_TAU)."""
    return sum(math.exp(-q / FC_TAU) for q in range(k))


def _fc_backtest(rows):
    """Prueba la previsión con tu historial: desde cada partida con puntuación, qué habría previsto para las 1…20
    partidas siguientes y qué pasó. Devuelve los errores a 10 partidas (frente a la recta de antes y a «te
    quedas igual»), el ruido por partida que el modelo no explica y, para cada distancia, los cuantiles de
    tus errores reales (con ellos se dibuja el margen)."""
    sc = [i for i, r in enumerate(rows) if r["premier_new"]]
    resid = [[] for _ in range(FC_HORIZON + 1)]
    e_m, e_lin, e_flat, obs, mod = [], [], [], [], []
    for a in range(15, len(sc)):
        i = sc[a]
        prev = [rows[k]["premier_new"] for k in sc[a - 14:a + 1]]
        if any(abs(y - x) > FC_RESET for x, y in zip(prev, prev[1:])):
            continue
        m = _fc_model(rows, i)
        ev = m["p"] * m["g"] - (1 - m["p"]) * m["l"]
        var1 = (m["p"] * (1 - m["p"]) * (m["g"] + m["l"]) ** 2 + m["p"] * statistics.pvariance(m["wins"])
                + (1 - m["p"]) * statistics.pvariance(m["losses"]))
        cur = last = rows[i]["premier_new"]
        ys = [rows[k]["premier_new"] for k in sc[max(0, a - 29):a + 1]]
        xs = list(range(len(ys)))
        mx, my = statistics.mean(xs), statistics.mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0
        k = 0
        for j in range(i + 1, len(rows)):
            if rows[j]["result"] not in ("W", "L"):
                continue
            k += 1
            if k > FC_HORIZON:
                break
            v = rows[j]["premier_new"]
            if not v:
                continue
            if abs(v - last) > FC_RESET:       # temporada nueva: se deja de seguir este punto
                break
            last = v
            c = cur + ev * _fc_steps(k)
            resid[k].append(v - c)
            if k == 10:
                e_m.append(abs(v - c))
                e_lin.append(abs(cur + slope * 10 - v))
                e_flat.append(abs(cur - v))
                obs.append((v - c) ** 2 / 10)
                mod.append(var1)
    if len(e_m) < 10:
        return None
    raw = {k: (len(resid[k]), [_q(resid[k], f) for f in (0.1, 0.25, 0.75, 0.9)])
           for k in range(1, FC_HORIZON + 1) if len(resid[k]) >= 30}
    qs = _fc_smooth(raw)
    return {"n": len(e_m), "mae": round(statistics.mean(e_m)), "mae_linear": round(statistics.mean(e_lin)),
            "mae_flat": round(statistics.mean(e_flat)),
            "extra_sd": round(math.sqrt(max(0.0, statistics.mean(obs) - statistics.mean(mod)))), "q": qs}


def _fc_smooth(raw):
    """Cuantiles de tus errores a cada distancia, suavizados: e(k) = a·k + b·√k (el ruido de un paseo al azar
    crece con √k y un sesgo del modelo, con k), ajustado por mínimos cuadrados con el peso de los casos que hay
    a cada distancia. Así la banda no sale dentada y llega hasta 20 partidas aunque allí haya pocos casos."""
    if len(raw) < 4:
        return {k: [round(x) for x in q] for k, (n, q) in raw.items()}
    fits = []
    for j in range(4):
        s11 = sum(n * k * k for k, (n, q) in raw.items())
        s12 = sum(n * k ** 1.5 for k, (n, q) in raw.items())
        s22 = sum(n * k for k, (n, q) in raw.items())
        t1 = sum(n * k * q[j] for k, (n, q) in raw.items())
        t2 = sum(n * math.sqrt(k) * q[j] for k, (n, q) in raw.items())
        det = s11 * s22 - s12 * s12
        fits.append(((t1 * s22 - t2 * s12) / det, (s11 * t2 - s12 * t1) / det) if det else (0.0, 0.0))
    return {k: sorted(round(a * k + b * math.sqrt(k)) for a, b in fits) for k in range(1, FC_HORIZON + 1)}


def _q(xs, f):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(f * (len(xs) - 1)))))]


def _fc_sim(m, cur, rng, sims=FC_SIMS, horizon=FC_HORIZON, extra_sd=200.0, up=None, down=None, long=50):
    """Simula sims rachas de partidas. En cada una la probabilidad de ganar es incierta (Beta) y vuelve hacia
    la de equilibrio en unas FC_TAU partidas; cada partida suma o resta una de tus subidas o bajadas reales
    más un ruido normal (extra_sd). Devuelve (puntuación tras cada partida [k][sim], primera partida en llegar
    a up, primera en bajar de down)."""
    at = [[] for _ in range(horizon + 1)]
    hit, drop = [], []
    for _ in range(sims):
        pp = rng.betavariate(m["a"], m["b"])
        v, h, d = cur, None, None
        for k in range(1, max(horizon, long) + 1):
            pk = m["p_eq"] + (pp - m["p_eq"]) * math.exp(-(k - 1) / FC_TAU)
            step = rng.choice(m["wins"]) if rng.random() < pk else -rng.choice(m["losses"])
            v = max(0.0, v + step + rng.gauss(0.0, extra_sd))
            if k <= horizon:
                at[k].append(v)
            if h is None and up is not None and v >= up:
                h = k
            if d is None and down and v < down:
                d = k
        hit.append(h)
        drop.append(d)
    return at, hit, drop


def premier_forecast():
    rows = db.q("""SELECT played_at, result, premier_old, premier_new FROM matches WHERE mode='premier'
                   AND status='finished' ORDER BY played_at""")
    scored = [r for r in rows if r["premier_new"]]
    if len(scored) < 6:
        return {"ok": False, "n": len(scored)}
    key = (len(rows), rows[-1]["played_at"], scored[-1]["premier_new"])
    if _fc_cache.get("key") == key:
        return _fc_cache["out"]
    import random
    bt = _fc_backtest(rows)
    cur = scored[-1]["premier_new"]
    m = _fc_model(rows)
    p, g, l = m["p"], m["g"], m["l"]
    ev = p * g - (1 - p) * l
    tier = 5000
    next_tier = (int(cur) // tier + 1) * tier
    floor = (int(cur) // tier) * tier
    rng = random.Random(int(cur) * 31 + m["n"])
    at, hit, drop = _fc_sim(m, cur, rng, extra_sd=(bt or {}).get("extra_sd", 200.0), up=next_tier, down=floor)
    # Centro: tu puntuación más la tendencia que se apaga. Margen: tus errores reales a esa distancia (si hay
    # bastantes; si no, los de la simulación)
    qs = (bt or {}).get("q") or {}
    proj = []
    for k in range(1, FC_HORIZON + 1):
        c = cur + ev * _fc_steps(k)
        q = qs.get(k)
        if q:
            lo, lo50, hi50, hi = (c + x for x in q)
        else:
            lo, lo50, hi50, hi = (_q(at[k], f) for f in (0.1, 0.25, 0.75, 0.9))
        proj.append({"k": k, "v": round(c), "lo": round(lo), "lo50": round(lo50), "hi50": round(hi50), "hi": round(hi)})
    reach = sorted(h for h in hit if h is not None)
    to_tier = reach[len(hit) // 2] if len(reach) > len(hit) // 2 else None     # mediana (si llega la mitad)
    now = datetime.fromisoformat(rows[-1]["played_at"])
    recent = [r for r in rows if datetime.fromisoformat(r["played_at"]) >= now - timedelta(days=28)]
    per_week = round(len(recent) / 4, 1)
    kw = max(1, min(FC_HORIZON, round(per_week))) if per_week else None
    # Historia desde el último salto grande (temporada nueva o puntuación oculta tras no jugar)
    start = 0
    for i in range(1, len(scored)):
        if abs(scored[i]["premier_new"] - scored[i - 1]["premier_new"]) > FC_RESET:
            start = i
    hist = scored[max(start, len(scored) - 40):]
    res30 = [r["result"] for r in rows if r["result"] in ("W", "L")][-30:]
    out = {"ok": True, "current": cur, "best": max(r["premier_new"] for r in scored[start:]),
           "best_all": max(r["premier_new"] for r in scored),
           "ev": round(ev, 1), "slope": round(ev, 1), "p": round(100 * p, 1), "p_eq": round(100 * m["p_eq"], 1),
           "w": m["w"], "n": m["n"], "w30": res30.count("W"), "n30": len(res30),
           "gain": round(g), "loss": round(l), "n_gain": len(m["wins"]), "n_loss": len(m["losses"]),
           "per_week": per_week, "week": proj[kw - 1]["v"] if kw else None,
           "week_lo": proj[kw - 1]["lo"] if kw else None, "week_hi": proj[kw - 1]["hi"] if kw else None,
           "in10": proj[9]["v"], "in10_lo": proj[9]["lo"], "in10_hi": proj[9]["hi"],
           "next_tier": next_tier, "to_tier": to_tier, "need": next_tier - cur,
           "wins_needed": math.ceil((next_tier - cur) / g) if g else None,
           "p_tier10": round(100 * sum(1 for h in hit if h and h <= 10) / len(hit)),
           "p_tier20": round(100 * sum(1 for h in hit if h and h <= 20) / len(hit)),
           "floor": floor, "p_drop10": round(100 * sum(1 for d in drop if d and d <= 10) / len(drop)) if floor else None,
           "history": [{"at": r["played_at"], "v": r["premier_new"]} for r in hist], "projection": proj,
           "backtest": {k: v for k, v in bt.items() if k != "q"} if bt else None, "calibrated": bool(qs)}
    _fc_cache["key"], _fc_cache["out"] = key, out
    return out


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
