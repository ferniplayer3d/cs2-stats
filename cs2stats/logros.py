"""Logros: se calculan con tus partidas (las de la cuenta elegida), en orden, para saber cuándo y en qué
partida conseguiste cada nivel.

Fuentes: la tabla matches (todas las partidas: en vivo, demos y csstats), rounds y weapon_kills (las que
tienen demo o se siguieron en vivo), los clutches de extras.py y las jugadas especiales de las
repeticiones 2D (paredes, sin mira, humo, cegado y fuego amigo), que se resumen una vez y se guardan.
"""
import json
import threading
from collections import defaultdict
from datetime import datetime

from . import db

SESSION_GAP_MIN = 100            # igual que el aviso de descanso: más tiempo entre partidas = otra sesión
POINTS = (10, 25, 50)            # bronce, plata, oro
SINGLE_POINTS = 25
PISTOLS = {"glock", "usp_silencer", "hkp2000", "p250", "fiveseven", "tec9", "cz75a", "deagle", "elite", "revolver"}
NOT_WEAPONS = {"world", "?", "", "planted_c4", "c4"}

CATS = [
    ("trayectoria", "Trayectoria", "Todas tus partidas"),
    ("bajas", "Bajas y puntería", "Todas tus partidas"),
    ("impacto", "Impacto en la partida", "Todas tus partidas"),
    ("clutch", "Clutches", "Solo partidas con demo"),
    ("utilidad", "Utilidad", "Partidas con demo o seguidas en vivo"),
    ("premier", "Premier", "Tu puntuación Premier"),
    ("especial", "Jugadas especiales", "Solo partidas con demo"),
    ("secreto", "Secretos", "Se descubren al conseguirlos"),
]

# id, categoría, icono, nombre, descripción ({0} = objetivo), métrica, niveles
DEFS = [
    ("veterano", "trayectoria", "🎖️", "Veterano", "Juega {0} partidas", "matches", (50, 250, 1000)),
    ("ganador", "trayectoria", "🏆", "Ganador", "Gana {0} partidas", "wins", (25, 150, 500)),
    ("racha", "trayectoria", "🔥", "En racha", "Gana {0} partidas seguidas", "streak", (3, 5, 8)),
    ("trotamundos", "trayectoria", "🗺️", "Trotamundos", "Gana en {0} mapas distintos", "maps_won", (4, 7, 10)),
    ("paliza", "trayectoria", "💥", "Paliza", "Gana dejando al rival con 3 rondas o menos", "rout", (1,)),
    ("remontada", "trayectoria", "↩️", "Remontada", "Gana una partida tras ir perdiendo por 6 rondas o más", "comeback", (1,)),
    ("maraton", "trayectoria", "⏱️", "Maratón", "Juega {0} partidas en una misma sesión", "session_n", (6,)),

    ("carnicero", "bajas", "🔪", "Carnicero", "Consigue {0} bajas en total", "kills", (1000, 5000, 15000)),
    ("masacre", "bajas", "☠️", "Masacre", "Haz {0} bajas en una sola partida", "best_kills", (25, 30, 40)),
    ("cuatro", "bajas", "4️⃣", "Cuatro de cuatro", "Haz 4 bajas en una ronda {0} veces", "k4", (1, 10, 50)),
    ("ace", "bajas", "🃏", "ACE", "Elimina a los 5 rivales en una ronda {0} veces", "k5", (1, 5, 15)),
    ("cazacabezas", "bajas", "🎯", "Cazacabezas", "Partida con 15 bajas o más y al menos un 60 % a la cabeza", "hs_game", (1,)),
    ("francotirador", "bajas", "🔭", "Francotirador", "Consigue {0} bajas con AWP", "awp", (100, 500, 2000)),
    ("pistolero", "bajas", "🔫", "Pistolero", "Consigue {0} bajas con pistola", "pistol", (100, 500, 1500)),
    ("navajazo", "bajas", "🗡️", "Navajazo", "Mata a un rival con el cuchillo", "knife", (1,)),
    ("electricista", "bajas", "⚡", "Electricista", "Mata a un rival con la Zeus", "taser", (1,)),
    ("coleccionista", "bajas", "🧰", "Coleccionista", "Consigue bajas con {0} armas distintas", "weapons", (10, 20, 30)),

    ("estrella", "impacto", "⭐", "Estrella", "Saca un rating de {0} en una partida", "best_rating", (1.5, 2.0, 2.5)),
    ("demoledor", "impacto", "🧨", "Demoledor", "Haz {0} de ADR en una partida", "best_adr", (120, 150, 200)),
    ("mvp", "impacto", "🥇", "MVP", "Sé MVP {0} veces en una partida", "best_mvps", (5, 8, 10)),
    ("abrelatas", "impacto", "🚪", "Abrelatas", "Gana {0} duelos iniciales en una partida", "best_open", (4, 6, 8)),
    ("util", "impacto", "🤝", "Siempre útil", "Partida con un KAST del 90 % o más", "kast90", (1,)),

    ("sangrefria", "clutch", "🧊", "Sangre fría", "Gana un 1v2", "clutch_vs", (2,)),
    ("heroe", "clutch", "🦸", "Héroe", "Gana un 1v3", "clutch_vs", (3,)),
    ("leyenda", "clutch", "👑", "Leyenda", "Gana un 1v4", "clutch_vs", (4,)),
    ("imposible", "clutch", "🌌", "Imposible", "Gana un 1v5", "clutch_vs", (5,)),
    ("senorclutch", "clutch", "🎩", "Señor del clutch", "Gana {0} clutches en total", "clutches", (10, 25, 50)),

    ("deslumbrante", "utilidad", "💡", "Deslumbrante", "Ciega a {0} enemigos en total", "flashed", (100, 500, 1500)),
    ("piromano", "utilidad", "🔥", "Pirómano", "Haz {0} de daño con granadas en una partida", "best_util", (150, 300, 500)),

    ("p5", "premier", "🩶", "Premier 5.000", "Llega a 5.000 puntos de Premier", "premier", (5000,)),
    ("p10", "premier", "🩵", "Premier 10.000", "Llega a 10.000 puntos de Premier", "premier", (10000,)),
    ("p15", "premier", "💙", "Premier 15.000", "Llega a 15.000 puntos de Premier", "premier", (15000,)),
    ("p20", "premier", "💜", "Premier 20.000", "Llega a 20.000 puntos de Premier", "premier", (20000,)),
    ("p25", "premier", "❤️", "Premier 25.000", "Llega a 25.000 puntos de Premier", "premier", (25000,)),
    ("p30", "premier", "💛", "Premier 30.000", "Llega a 30.000 puntos de Premier", "premier", (30000,)),
    ("subidon", "premier", "📈", "Subidón", "Gana {0} puntos de Premier o más en una sesión", "session_gain", (500,)),

    ("atravesado", "especial", "🧱", "Atravesado", "Mata a un rival a través de una pared", "wb", (1,)),
    ("sinmira", "especial", "👀", "Sin mira", "Mata con AWP o Scout sin apuntar con la mira", "ns", (1,)),
    ("aciegas", "especial", "🌫️", "A ciegas", "Mata a un rival a través de un humo", "smk", (1,)),
    ("deslumbrado", "especial", "😵", "Deslumbrado", "Mata a un rival estando cegado", "bl", (1,)),
    ("rondapistola", "especial", "🔫", "Ronda pistola", "Haz 3 bajas o más en una ronda de pistola", "pistol_round", (1,)),

    ("noctambulo", "secreto", "🦉", "Noctámbulo", "Termina una partida entre las 3 y las 6 de la madrugada", "night", (1,)),
    ("tablas", "secreto", "🤝", "Tablas", "Empata una partida 12–12", "draw", (1,)),
    ("fuegoamigo", "secreto", "🙈", "Fuego amigo", "Mata a un compañero de equipo", "tk", (1,)),
]


# ---------------------------------------------------------------- Jugadas especiales (repeticiones 2D)
_JKEY = "logros_jugadas"
_jlock = threading.Lock()


def _replay_summary(mid):
    """Resumen de una repetición: [veces, primera ronda] de cada jugada especial tuya."""
    from . import replay
    if not replay.available(mid):
        return None
    d = replay.load(mid)
    me = str(d.get("me") or "")
    out = {k: [0, None] for k in ("wb", "ns", "smk", "bl", "tk")}
    for r in d.get("rounds", []):
        for k in r.get("kills", []):
            if str(k.get("a")) != me or k.get("a") == k.get("v"):
                continue
            for f in ("wb", "ns", "smk", "bl", "tk"):
                if k.get(f) and (f == "tk" or not k.get("tk")):
                    out[f][0] += 1
                    out[f][1] = out[f][1] or r.get("n")
    return out


def _jugadas(ids):
    with _jlock:
        try:
            cache = json.loads(db.get_setting(_JKEY) or "{}")
        except ValueError:
            cache = {}
        changed = False
        for mid in ids:
            if str(mid) in cache:
                continue
            try:
                s = _replay_summary(mid)
            except Exception as e:  # repetición rota: se vuelve a intentar otro día
                print("[logros]", mid, e)
                s = None
            if s is not None:
                cache[str(mid)] = s
                changed = True
        if changed:
            db.set_setting(_JKEY, json.dumps(cache, separators=(",", ":")))
        return cache


# ---------------------------------------------------------------- Cálculo
def _ts(s):
    try:
        return datetime.fromisoformat(str(s)[:19])
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Reinicio (Configuración → Logros)
# Como el de los niveles: no se borra nada, solo cuentan las partidas posteriores a la última registrada en
# ese momento. Por cuenta, con el reinicio anterior guardado para poder deshacerlo.
def _reset_key():
    return f"logros_reinicio:{db.active_account() or ''}"


def reset_info():
    try:
        return json.loads(db.get_setting(_reset_key()) or "null")
    except ValueError:
        return None


def reset(undo=False):
    cur = reset_info()
    if undo:
        if not cur:
            return False
        prev = cur.get("prev")
        db.set_setting(_reset_key(), json.dumps(prev) if prev else "null")
        # Vuelven los logros de antes: que no salgan todos como «Nuevo» ni avisen otra vez
        db.ex("DELETE FROM settings WHERE key=?", (_k("logros_base"),))
    else:
        last = db.q1("SELECT COALESCE(max(id), 0) i FROM matches")["i"]
        if cur:
            cur.pop("prev", None)
        db.set_setting(_reset_key(), json.dumps({"after_id": last, "at": datetime.now().isoformat(timespec="seconds"), "prev": cur}))
        db.set_setting(_k("logros_base"), "[]")     # desde cero: lo que consigas a partir de ahora sí es nuevo
    db.set_setting(_k("logros_nuevos"), "[]")
    return True


def compute():
    after = int((reset_info() or {}).get("after_id") or 0)
    ms = db.q("""SELECT id, map, mode, played_at, ended_at, result, my_score, enemy_score, rounds, kills, deaths, hs_kills,
                        damage, utility_damage, enemies_flashed, mvps, kast_rounds, k4, k5, opening_kills, rating,
                        premier_old, premier_new, demo_file, source
                 FROM matches WHERE status='finished' AND COALESCE(mode,'') NOT IN ('custom') AND id > ? ORDER BY played_at""", (after,))
    ids = [m["id"] for m in ms]
    idl = ",".join(str(i) for i in ids) or "0"
    weap = defaultdict(dict)
    for r in db.q(f"SELECT match_id, weapon, kills FROM weapon_kills WHERE match_id IN ({idl}) AND kills > 0"):
        weap[r["match_id"]][r["weapon"]] = r["kills"]
    rnds = defaultdict(list)
    for r in db.q(f"SELECT match_id, num, won, kills FROM rounds WHERE match_id IN ({idl}) ORDER BY num"):
        rnds[r["match_id"]].append(r)
    clutches = defaultdict(list)
    try:
        from . import extras
        for c in extras.duels("status='finished'", [], full=True)["clutch_list"]:
            if c["won"]:
                clutches[c["match_id"]].append(c)
    except Exception as e:
        print("[logros] clutches:", e)
    jug = _jugadas([m["id"] for m in ms if m["demo_file"] or "demo" in (m["source"] or "")])
    try:
        from . import replay
        has_replay = {i for i in ids if replay.available(i)}
    except Exception:
        has_replay = set()

    state = {d[0]: {"val": 0, "got": [None] * len(d[6])} for d in DEFS}
    run = defaultdict(int)
    maps_won, weapons = set(), set()
    streak = 0
    sess_end, sess_n, sess_gain = None, 0, 0
    demo_n = 0

    for m in ms:
        mid, n_r = m["id"], m["rounds"] or 0
        rr = rnds.get(mid, [])
        if m["demo_file"] or "demo" in (m["source"] or ""):
            demo_n += 1
        start, end = _ts(m["played_at"]), _ts(m["ended_at"]) or _ts(m["played_at"])
        if start and sess_end and (start - sess_end).total_seconds() < SESSION_GAP_MIN * 60:
            sess_n += 1
        else:
            sess_n, sess_gain = 1, 0
        sess_end = end or start
        if m["premier_old"] and m["premier_new"]:
            sess_gain += m["premier_new"] - m["premier_old"]
        won = m["result"] == "W"
        streak = streak + 1 if won else 0
        if won and m["map"]:
            maps_won.add(m["map"])
        w = weap.get(mid, {})
        weapons.update(k for k in w if k not in NOT_WEAPONS)
        run["matches"] += 1
        run["wins"] += int(won)
        run["kills"] += m["kills"] or 0
        run["k4"] += m["k4"] or 0
        run["k5"] += m["k5"] or 0
        run["awp"] += w.get("awp", 0)
        run["pistol"] += sum(v for k, v in w.items() if k in PISTOLS)
        run["knife"] += sum(v for k, v in w.items() if k.startswith(("knife", "bayonet")))
        run["taser"] += w.get("taser", 0)
        run["flashed"] += m["enemies_flashed"] or 0
        run["clutches"] += len(clutches.get(mid, []))
        # deficit máximo en el marcador, ronda a ronda
        a = b = worst = 0
        for r in rr:
            a, b = a + (1 if r["won"] else 0), b + (0 if r["won"] else 1)
            worst = max(worst, b - a)
        vals = dict(run)
        where_round = {}
        vals.update({
            "streak": streak, "maps_won": len(maps_won), "weapons": len(weapons), "session_n": sess_n,
            "session_gain": sess_gain,
            "rout": 1 if won and (m["enemy_score"] or 0) <= 3 and (m["my_score"] or 0) >= 13 else 0,
            "comeback": 1 if won and worst >= 6 else 0,
            "best_kills": m["kills"] or 0,
            "hs_game": 1 if (m["kills"] or 0) >= 15 and (m["hs_kills"] or 0) >= 0.6 * m["kills"] else 0,
            "best_rating": (m["rating"] or 0) if n_r >= 10 else 0,
            "best_adr": round((m["damage"] or 0) / n_r, 1) if n_r >= 10 and m["damage"] else 0,
            "best_mvps": m["mvps"] or 0,
            "best_open": m["opening_kills"] or 0,
            "kast90": 1 if n_r >= 10 and m["kast_rounds"] and m["kast_rounds"] >= 0.9 * n_r else 0,
            "best_util": m["utility_damage"] or 0,
            "premier": max(m["premier_new"] or 0, m["premier_old"] or 0),
            "night": 1 if end and 3 <= end.hour < 6 else 0,
            "draw": 1 if m["result"] == "T" and m["my_score"] == m["enemy_score"] == 12 else 0,
        })
        cl = clutches.get(mid, [])
        if cl:
            best = max(cl, key=lambda c: c["vs"])
            vals["clutch_vs"] = best["vs"]
            where_round["clutch_vs"] = best["round"]
        pr = [r for r in rr if r["num"] in (1, 13) and (r["kills"] or 0) >= 3]  # MR12: la 13 abre el segundo tiempo
        if pr:
            vals["pistol_round"] = 1
            where_round["pistol_round"] = pr[0]["num"]
        j = jug.get(str(mid))
        if j:
            for f in ("wb", "ns", "smk", "bl", "tk"):
                if j[f][0]:
                    vals[f] = 1
                    where_round[f] = j[f][1]
        if m["kills"]:
            for r in rr:
                if (r["kills"] or 0) >= 5:
                    where_round.setdefault("k5", r["num"])
                elif (r["kills"] or 0) == 4:
                    where_round.setdefault("k4", r["num"])

        for d in DEFS:
            st, metric, goals = state[d[0]], d[5], d[6]
            v = vals.get(metric, 0)
            if v > st["val"]:
                st["val"] = v
            for i, g in enumerate(goals):
                if st["got"][i] is None and v >= g:
                    st["got"][i] = {"match_id": mid, "date": m["played_at"], "map": m["map"],
                                    "round": where_round.get(metric), "replay": mid in has_replay}

    items, got_n, tot_n, pts, max_pts = [], 0, 0, 0, 0
    for d in DEFS:
        st, goals = state[d[0]], d[6]
        tiers = [{"goal": g, "got": st["got"][i]} for i, g in enumerate(goals)]
        level = sum(1 for t in tiers if t["got"])
        tiered = len(goals) > 1
        for i, t in enumerate(tiers):
            p = POINTS[i] if tiered else SINGLE_POINTS
            max_pts += p
            tot_n += 1
            if t["got"]:
                pts += p
                got_n += 1
        val = st["val"]
        items.append({"id": d[0], "cat": d[1], "icon": d[2], "name": d[3], "desc": d[4], "metric": d[5],
                      "tiers": tiers, "level": level, "tiered": tiered, "value": val if isinstance(val, int) else round(val, 2),
                      "secret": d[1] == "secreto"})
    return {"cats": [{"id": c, "name": n, "note": t} for c, n, t in CATS], "items": items,
            "summary": {"got": got_n, "total": tot_n, "points": pts, "max_points": max_pts,
                        "matches": len(ms), "demo_matches": demo_n, "replays": len(has_replay),
                        "reset_at": (reset_info() or {}).get("at"), "can_undo": bool(reset_info())}}


# ---------------------------------------------------------------- Nuevos y avisos
def _k(name):
    return f"{name}:{db.active_account() or ''}"


def unlocked_keys(res):
    return {f"{it['id']}:{i}" for it in res["items"] for i, t in enumerate(it["tiers"]) if t["got"]}


def refresh(notify=False):
    """Calcula y apunta lo nuevo desde la última vez (para el «Nuevo» de las tarjetas y el aviso)."""
    res = compute()
    keys = unlocked_keys(res)
    base_raw = db.get_setting(_k("logros_base"))
    nuevos = set(json.loads(db.get_setting(_k("logros_nuevos")) or "[]"))
    if base_raw is None:      # la primera vez: todo lo que ya tenías no cuenta como nuevo
        fresh = set()
    else:
        fresh = keys - set(json.loads(base_raw))
    if base_raw is None or fresh:
        db.set_setting(_k("logros_base"), json.dumps(sorted(keys)))
    if fresh:
        nuevos |= fresh
        db.set_setting(_k("logros_nuevos"), json.dumps(sorted(nuevos)))
        if notify and notify_on():
            names = {it["id"]: it for it in res["items"]}
            txt = []
            for k in sorted(fresh):
                it, lvl = names[k.split(":")[0]], int(k.split(":")[1])
                txt.append(it["name"] + (f" ({('bronce', 'plata', 'oro')[lvl]})" if it["tiered"] else ""))
            from . import utils_extra
            utils_extra.notify_async("Logro conseguido · CS2 STATS" if len(txt) == 1 else f"{len(txt)} logros nuevos · CS2 STATS",
                                     ", ".join(txt[:6]) + (" y más" if len(txt) > 6 else "") + ". Míralos en la pestaña Logros.")
    res["new"] = sorted(nuevos & keys)
    res["notify"] = notify_on()
    return res


def new_count():
    try:
        return len(json.loads(db.get_setting(_k("logros_nuevos")) or "[]"))
    except ValueError:
        return 0


def mark_seen():
    db.set_setting(_k("logros_nuevos"), "[]")


def notify_on():
    return db.get_setting("logros_aviso", "1") != "0"


def set_notify(on):
    db.set_setting("logros_aviso", "1" if on else "0")


def check_async():
    """Tras importar una partida: busca logros nuevos de la cuenta elegida y avisa con Windows."""
    def run():
        db.scoped(True)
        try:
            refresh(notify=True)
        except Exception as e:
            print("[logros]", e)
        finally:
            db.scoped(False)
    threading.Thread(target=run, daemon=True).start()


def warm_async():
    """Al arrancar: resume las repeticiones que falten para que la pestaña abra rápido."""
    def run():
        try:
            ids = [r["id"] for r in db.q_all("SELECT id FROM matches WHERE demo_file IS NOT NULL OR source LIKE '%demo%'")]
            _jugadas(ids)
        except Exception as e:
            print("[logros]", e)
    threading.Thread(target=run, daemon=True).start()
