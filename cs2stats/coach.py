"""Entrenador: errores por ronda, plan de entrenamiento semanal y economía ronda a ronda.

Sale de lo que ya guarda la app de tus demos: las bajas con su tick y posición, las granadas
(match_spatial), las rondas con el valor del equipo de cada bando (rounds) y tu nivel frente a los
jugadores de tus partidas (nivel.py). No lee nada nuevo de CS2.
"""
import math
from collections import Counter, defaultdict
from datetime import date

from . import db
from .analysis import TICKRATE, _demo_rows, _round_facts, _rounds_of

# ================================================================ Errores por ronda
# Cada error: clave -> (nombre, consejo, peso). El peso ordena lo que más te cuesta rondas.
MISTAKES = {
    "entry_noflash": ("Primera muerte sin flash",
                      "Moriste el primero sin que tu equipo tirara una flash antes. Entra detrás de una flash "
                      "(tuya o de un compañero) o deja que el primer contacto lo busque otro.", 3),
    "untraded": ("Muerte sin cambio",
                 "Nadie devolvió tu muerte en 5 segundos: estabas demasiado lejos de tus compañeros. "
                 "Juega a distancia de intercambio (que alguien pueda asomar justo después de ti).", 2),
    "advantage": ("Muerte con ventaja",
                  "Moriste cuando tu equipo tenía más jugadores vivos y la ronda se perdió. Con ventaja no hace falta "
                  "buscar duelos: juega junto a tu equipo y deja que el rival venga a ti.", 3),
    "save": ("Tocaba salvar",
             "Te quedaste solo contra 3 o más con equipo caro y moriste. Escóndete y guarda el arma: "
             "ese rifle vale una ronda entera de compra.", 2),
    "teamflash": ("Flash a tu equipo",
                  "Tu flash cegó a compañeros. Avisa antes de tirarla o lánzala para que explote por encima "
                  "de la esquina, no delante de los tuyos.", 1),
    "same_spot": ("Mismo sitio",
                  "Moriste varias veces en el mismo punto de la partida: el rival ya te espera ahí. "
                  "Cambia de posición o de forma de asomar después de morir una vez.", 2),
}
FLASH_BEFORE = 4 * TICKRATE      # una flash de tu equipo en estos ticks antes de tu muerte cuenta como apoyo
SAME_SPOT_UNITS = 220            # unidades del juego: dos muertes más cerca que esto son «el mismo sitio»


def _alive_at(kills, roster, side, en, t, rn):
    """Jugadores vivos de cada lado en la ronda rn justo antes del tick t."""
    dead = {k["v"] for k in kills if k["r"] == rn and k["t"] < t}
    return len(roster.get(side, set()) - dead), len(roster.get(en, set()) - dead)


def _match_mistakes(m, rinfo):
    d, me = m["data"], str(m["my_steamid"])
    kills = sorted((k for k in d.get("kills", []) if not k.get("tk")), key=lambda k: k["t"])
    util = d.get("utility", [])
    scale = d.get("scale") or 5.0
    facts = _round_facts(d, me, rinfo)
    roster = defaultdict(lambda: defaultdict(set))
    for p in d.get("positions", []):
        if p.get("s"):
            roster[p["r"]][p["s"]].add(p["p"])
    for k in kills:
        if k.get("a") and k.get("as_"):
            roster[k["r"]][k["as_"]].add(k["a"])
        if k.get("v") and k.get("vs"):
            roster[k["r"]][k["vs"]].add(k["v"])
    out = []

    def add(kind, rn, tick, extra=""):
        ri = rinfo.get(rn) or {}
        out.append({"match_id": m["id"], "map": m["map"], "played_at": m["played_at"], "round": rn,
                    "side": (facts.get(rn) or {}).get("side") or ri.get("my_side"), "won": bool(ri.get("won")),
                    "kind": kind, "label": MISTAKES[kind][0], "detail": extra, "tick": max(0, int(tick) - 5 * TICKRATE),
                    "death_tick": int(tick), "result": m["result"], "score_line": f"{m['my_score']}–{m['enemy_score']}"})

    deaths = []
    for rn, f in facts.items():
        dth, side = f.get("death"), f.get("side")
        ri = rinfo.get(rn) or {}
        if not dth or not side:
            continue
        en = "CT" if side == "T" else "T"
        won = bool(ri.get("won"))
        deaths.append((rn, dth, side))
        mine_alive, them_alive = _alive_at(kills, roster[rn], side, en, dth["t"], rn)
        if f.get("opening") is False:
            sup = [u for u in util if u["k"] == "flash" and u.get("s") == side and u["r"] == rn
                   and 0 <= dth["t"] - u["t"] <= FLASH_BEFORE]
            if not sup:
                add("entry_noflash", rn, dth["t"])
        # sin cambio: había al menos 2 compañeros vivos que podían devolverla y nadie lo hizo
        if f.get("traded") is False and not won and f.get("opening") is not True and mine_alive >= 3:
            add("untraded", rn, dth["t"])
        if not won and mine_alive > them_alive and mine_alive >= 2:
            add("advantage", rn, dth["t"], f"{mine_alive} contra {them_alive}")
        if not won and mine_alive == 1 and them_alive >= 3 and (ri.get("my_equip") or 0) >= 3700:
            add("save", rn, dth["t"], f"1 contra {them_alive} con {ri.get('my_equip')} $ de equipo")
    for u in util:
        if u.get("p") == me and u["k"] == "flash" and (u.get("tm") or 0) >= 1 and (u.get("tm") or 0) > (u.get("en") or 0):
            add("teamflash", u["r"], u["t"] + 3 * TICKRATE,
                f"{u['tm']} compañero{'s' if u['tm'] > 1 else ''} cegado{'s' if u['tm'] > 1 else ''}"
                + ("" if u.get("en") else ", ningún rival"))
    # Mismo sitio: 3 o más muertes tuyas (mismo lado) a menos de SAME_SPOT_UNITS unas de otras
    used = set()
    for i, (rn, dth, side) in enumerate(deaths):
        if i in used or dth.get("vx") is None:
            continue
        group = [j for j, (r2, d2, s2) in enumerate(deaths) if j not in used and s2 == side and d2.get("vl") == dth.get("vl")
                 and d2.get("vx") is not None and math.hypot(d2["vx"] - dth["vx"], d2["vy"] - dth["vy"]) * scale <= SAME_SPOT_UNITS]
        if len(group) >= 3:
            used.update(group)
            rounds = sorted(deaths[j][0] for j in group)
            from . import callouts
            place = callouts.name(m["map"], callouts.zone_at(m["map"], dth["vx"], dth["vy"], dth.get("vl", "")))
            for j in group:
                add("same_spot", deaths[j][0], deaths[j][1]["t"],
                    f"{len(group)} veces{' en ' + place if place else ''} (rondas {', '.join(map(str, rounds))})")
    return out, len(deaths)


def mistakes(where="1=1", args=()):
    ms = _demo_rows(where, args)
    rinfo = _rounds_of([m["id"] for m in ms])
    items, deaths, rounds = [], 0, 0
    per_match = []
    for m in ms:
        got, nd = _match_mistakes(m, rinfo[m["id"]])
        items += got
        deaths += nd
        rounds += len(rinfo[m["id"]])
        per_match.append({"id": m["id"], "map": m["map"], "played_at": m["played_at"], "result": m["result"],
                          "score_line": f"{m['my_score']}–{m['enemy_score']}", "n": len(got)})
    counts = defaultdict(int)
    for it in items:
        counts[it["kind"]] += 1
    summary = sorted(({"kind": k, "label": MISTAKES[k][0], "tip": MISTAKES[k][1], "n": n,
                       "per10": round(10 * n / max(1, rounds), 2), "weight": MISTAKES[k][2] * n}
                      for k, n in counts.items()), key=lambda s: -s["weight"])
    items.sort(key=lambda x: (x["played_at"] or "", -x["round"]), reverse=True)
    return {"matches": len(ms), "rounds": rounds, "deaths": deaths, "items": items, "summary": summary,
            "per_match": per_match, "kinds": {k: {"label": v[0], "tip": v[1]} for k, v in MISTAKES.items()}}


# ================================================================ Plan de entrenamiento semanal
# Ejercicios: mapas gratuitos del Workshop de Steam y apartados de la propia app. Minutos por sesión.
DRILLS = {
    "first_acc": [("Aim Botz: 100 bajas parado con la AK, solo a la cabeza y con la primera bala", 10, "workshop"),
                  ("Deathmatch: solo toques de 1-2 balas, nada de ráfagas largas", 15, "dm")],
    "xhair": [("Prefire de tu mapa más jugado (mapas «prefire» del Workshop): la mira siempre a la altura de la cabeza", 10, "workshop"),
              ("Deathmatch andando: al doblar cada esquina, la mira ya en el borde donde saldrá el rival", 10, "dm")],
    "ttk": [("Fast Aim / Reflex Training: rondas de 60 s intentando mejorar tu tiempo", 10, "workshop"),
            ("Aim Botz con los bots en movimiento: un disparo a la cabeza y cambia de objetivo", 10, "workshop")],
    "ttd": [("Fast Aim / Reflex Training: rondas de 60 s intentando mejorar tu tiempo", 10, "workshop"),
            ("Prefire de tu mapa más jugado: espera en cada ángulo con la mira puesta y dispara en cuanto aparezca", 10, "workshop")],
    "sacc": [("Deathmatch: para del todo antes de cada disparo y tira ráfagas de 2-3 balas", 15, "dm"),
             ("Aim Botz a media distancia: toques de 3 balas a la cabeza con la AK", 10, "workshop")],
    "spray": [("Recoil Master (Workshop): el patrón de la AK y la M4 contra la pared, 5 minutos cada una", 10, "workshop"),
              ("Aim Botz: ráfagas de 10 balas a un bot a 15 m, siguiendo el patrón", 10, "workshop")],
    "still": [("Aim Botz: muévete de lado a lado y dispara solo tras el counter-strafe (tecla contraria)", 10, "workshop"),
              ("Deathmatch: cada duelo con un paso lateral y counter-strafe antes del primer disparo", 15, "dm")],
    "hs_hits": [("Aim Botz a distancia media: 100 disparos a la cabeza con la M4 o la AK, sin agacharte", 10, "workshop"),
                ("Deathmatch solo con Desert Eagle: obliga a apuntar a la cabeza", 10, "dm")],
    "blind_r": [("Aprende 3 flashes de tu mapa más jugado en Lineups y practícalas en partida privada", 15, "lineups"),
                ("En cada ronda T, tira al menos una granada útil antes de entrar", 0, "match")],
    "adr": [("Retakes o Deathmatch por equipos: juega rondas enteras buscando hacer daño, no solo bajas", 15, "dm"),
            ("Revisa en la Replay 2 rondas perdidas: ¿dónde podías haber hecho daño antes de morir?", 10, "app")],
}
MISTAKE_DRILLS = {
    "entry_noflash": ("Practica 2 flashes de entrada (pop flash) de tu mapa en Lineups", 10, "lineups"),
    "untraded": ("En partida: juega pegado a un compañero (que pueda cambiar tu muerte) en todas las rondas", 0, "match"),
    "advantage": ("En partida: con ventaja numérica, quédate con tu equipo y no busques duelos sueltos", 0, "match"),
    "save": ("En partida: si quedas 1 contra 3 o más sin opciones, salva el arma", 0, "match"),
    "teamflash": ("Practica en partida privada tus flashes: que exploten por encima de la esquina", 10, "lineups"),
    "same_spot": ("Revisa en Errores por ronda dónde mueres varias veces y prepara otra forma de jugar ese sitio", 10, "app"),
}
AXIS_LABEL = {"first_acc": "Puntería", "xhair": "Mira", "ttk": "Rapidez", "ttd": "Rapidez", "hs_hits": "Cabeza",
              "blind_r": "Utilidad", "adr": "Impacto", "sacc": "Precisión", "spray": "Ráfaga", "still": "Counter-strafe"}
DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


AIM_PARTS = ("first_acc", "sacc", "spray", "still")    # lo que hay dentro del eje «Puntería»


def _aim_focus(lv):
    """Dentro de «Puntería», la parte que peor llevas frente a la media de tu rango: primera bala, precisión con
    el rival a la vista, ráfaga o counter-strafe (así los ejercicios van a lo que falla de verdad)."""
    M = {m["key"]: m for m in lv.get("metrics", [])}
    me, ref = lv.get("me") or {}, lv.get("sel") or {}
    worst, gap0 = None, None
    for k in AIM_PARTS:
        if me.get(k) is None or not ref.get(k):
            continue
        gap = (me[k] - ref[k]) / abs(ref[k]) * (1 if M.get(k, {}).get("higher", True) else -1)
        if gap0 is None or gap < gap0:
            worst, gap0 = k, gap
    return worst


def training(where="1=1", args=()):
    from . import nivel
    lv = nivel.level(where, args)
    hexa = [h for h in lv.get("hexagon", []) if h.get("me") is not None]
    if not hexa:
        return {"ready": False, "matches": lv.get("matches", 0)}
    weak = sorted(hexa, key=lambda h: h["me"])[:3]
    focus = _aim_focus(lv) or "first_acc"
    for h in weak:
        if h["key"] == "first_acc":
            h["drill_key"] = focus
    mk = mistakes(where, args)
    top_mistakes = [s for s in mk["summary"] if s["n"] >= 2][:2]
    # Semana: 3 días con el punto más flojo, 2 con el segundo, 1 con el tercero, 1 de descanso o partida
    order = [weak[0], weak[1] if len(weak) > 1 else weak[0], weak[0], weak[2] if len(weak) > 2 else weak[0],
             weak[1] if len(weak) > 1 else weak[0], weak[0], None]
    days, seen = [], Counter()
    for i, ax in enumerate(order):
        tasks = []
        if ax is not None:
            dk = ax.get("drill_key", ax["key"])
            drills = DRILLS.get(dk) or DRILLS.get(ax["key"], [])
            d1 = drills[seen[dk] % len(drills)] if drills else None     # cada vez que sale el eje, otro ejercicio
            seen[dk] += 1
            if d1:
                tasks.append({"text": d1[0], "min": d1[1], "kind": d1[2], "axis": AXIS_LABEL.get(dk, ax["label"])})
            tasks.append({"text": "Calentamiento: 5 min de Deathmatch antes de jugar", "min": 5, "kind": "dm", "axis": "Calentar"})
        if top_mistakes and (i in (1, 4) or ax is None):
            mkey = top_mistakes[0 if i != 4 else -1]["kind"]
            t = MISTAKE_DRILLS.get(mkey)
            if t:
                tasks.append({"text": t[0], "min": t[1], "kind": t[2], "axis": MISTAKES[mkey][0]})
        if ax is None and not tasks:
            tasks.append({"text": "Descanso o partidas sin presión: aplica lo practicado", "min": 0, "kind": "rest", "axis": "Descanso"})
        days.append({"day": DAYS[i], "focus": AXIS_LABEL.get(ax["key"], ax["label"]) if ax else "Repaso", "tasks": tasks})
    y, w, _ = date.today().isocalendar()
    return {"ready": True, "week": f"{y}-W{w:02d}", "matches": lv.get("matches", 0),
            "weak": [{"key": h["key"], "label": AXIS_LABEL.get(h["key"], h["label"]), "score": h["me"],
                      "value": h.get("me_v"), "focus": AXIS_LABEL.get(h["drill_key"]) if h.get("drill_key") else None}
                     for h in weak],
            "all": [{"key": h["key"], "label": AXIS_LABEL.get(h["key"], h["label"]), "score": h["me"]} for h in hexa],
            "mistakes": [{"kind": s["kind"], "label": s["label"], "n": s["n"]} for s in top_mistakes],
            "days": days, "total_min": sum(t["min"] for d in days for t in d["tasks"])}


# ================================================================ Economía ronda a ronda
def _buy(num, eq, half=12):
    if num in (1, half + 1):
        return "pistol"
    if eq is None:
        return None
    return "eco" if eq < 1500 else "force" if eq < 3500 else "full"


BUY_SHORT = {"pistol": "Pistolas", "eco": "Eco", "force": "Forzada", "full": "Completa"}


def economy_rounds(where="1=1", args=(), mid=None):
    ms = db.q(f"""SELECT m.id, m.map, m.played_at, m.result, m.my_score, m.enemy_score, m.rounds
                  FROM matches m WHERE m.id IN (SELECT id FROM matches WHERE {where})
                  AND EXISTS (SELECT 1 FROM rounds r WHERE r.match_id = m.id AND r.team_equip IS NOT NULL)
                  ORDER BY m.played_at DESC""", args)
    if not ms:
        return {"matches": []}
    rows = db.q(f"""SELECT * FROM rounds WHERE match_id IN ({','.join(str(int(m['id'])) for m in ms)}) ORDER BY match_id, num""")
    by = defaultdict(list)
    for r in rows:
        by[r["match_id"]].append(r)
    tot = {"lost_equip": 0, "should_save": 0, "desync": 0, "alone_buy": 0, "rounds": 0, "force_n": 0, "force_won": 0}

    def flags_for(rs):
        idx = {r["num"]: r for r in rs}
        out = []
        for r in rs:
            mine, team, them = _buy(r["num"], r["my_equip"]), _buy(r["num"], r["team_equip"]), _buy(r["num"], r["enemy_equip"])
            nxt = idx.get(r["num"] + 1)
            fl = []
            if r["died"] and not r["won"] and (r["my_equip"] or 0) >= 1000 and r["num"] not in (1, 13):
                fl.append(("lost", f"Perdiste {r['my_equip']} $ de equipo"))
            if team == "force" and them == "full" and not r["won"] and nxt and nxt["num"] != 13 \
                    and _buy(nxt["num"], nxt["team_equip"]) in ("eco", "force"):
                fl.append(("save", "Convenía ahorrar: la forzada salió mal y la ronda siguiente tampoco hubo compra completa"))
            if team == "full" and (r["my_equip"] or 0) < 2000 and r["num"] not in (1, 13):
                fl.append(("desync", "Tu equipo compró completo y tú no"))
            if team == "eco" and (r["my_equip"] or 0) >= 3500 and r["num"] not in (1, 13):
                fl.append(("alone", "Compraste fuerte mientras tu equipo ahorraba"))
            out.append({"num": r["num"], "side": r["my_side"], "won": bool(r["won"]), "died": bool(r["died"]),
                        "kills": r["kills"], "damage": r["damage"], "my_equip": r["my_equip"],
                        "team_equip": r["team_equip"], "enemy_equip": r["enemy_equip"],
                        "mine": mine, "team": team, "them": them, "flags": [{"k": k, "t": t} for k, t in fl]})
        return out

    summary = []
    for m in ms:
        rs = flags_for(by[m["id"]])
        lost = sum(r["my_equip"] or 0 for r in rs if any(f["k"] == "lost" for f in r["flags"]))
        tot["lost_equip"] += lost
        tot["rounds"] += len(rs)
        for r in rs:
            ks = {f["k"] for f in r["flags"]}
            tot["should_save"] += "save" in ks
            tot["desync"] += "desync" in ks
            tot["alone_buy"] += "alone" in ks
            if r["team"] == "force":
                tot["force_n"] += 1
                tot["force_won"] += r["won"]
        summary.append({**{k: m[k] for k in ("id", "map", "played_at", "result")},
                        "score_line": f"{m['my_score']}–{m['enemy_score']}", "lost_equip": lost,
                        "flags": sum(len(r["flags"]) for r in rs)})
    sel = next((m for m in ms if m["id"] == mid), ms[0])
    return {"matches": summary, "match": {**{k: sel[k] for k in ("id", "map", "played_at", "result")},
                                          "score_line": f"{sel['my_score']}–{sel['enemy_score']}",
                                          "rounds": flags_for(by[sel["id"]])},
            "totals": {**tot, "n": len(ms), "lost_per_match": round(tot["lost_equip"] / len(ms)),
                       "force_rate": round(100 * tot["force_won"] / tot["force_n"]) if tot["force_n"] else None},
            "labels": BUY_SHORT}
