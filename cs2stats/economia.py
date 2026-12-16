"""Economía de CS2: precios de verdad y qué te conviene comprar en cada ronda (en vivo, con GSI).

- Precios y recompensas por kill: de scripts/weapons.vdata_c del VPK de tu CS2, con la misma herramienta que usa el
  Visor 3D (Source 2 Viewer). Si no la tienes, se usan los de diciembre de 2026 (sacados igual).
- Reglas del dinero (bonus por derrota, premio por ganar, máximo…): de cfg/gamemode_competitive.cfg de tu CS2.
Todo se lee sin cambiar nada del juego. La recomendación solo usa lo que CS2 manda por Game State Integration
(tu dinero, tu equipo, el marcador y la fase de la ronda): no sabe el dinero de tus compañeros.
"""
import json
import re
import threading
import time

from . import config, db

# id del juego -> (comando de compra, nombre, bando: "T", "CT" o "" para los dos, categoría)
CATALOG = [
    ("weapon_glock", "glock", "Glock-18", "T", "pistol"),
    ("weapon_hkp2000", "hkp2000", "P2000", "CT", "pistol"),
    ("weapon_usp_silencer", "usp_silencer", "USP-S", "CT", "pistol"),
    ("weapon_elite", "elite", "Dual Berettas", "", "pistol"),
    ("weapon_p250", "p250", "P250", "", "pistol"),
    ("weapon_tec9", "tec9", "Tec-9", "T", "pistol"),
    ("weapon_fiveseven", "fiveseven", "Five-SeveN", "CT", "pistol"),
    ("weapon_cz75a", "cz75a", "CZ75-Auto", "", "pistol"),
    ("weapon_deagle", "deagle", "Desert Eagle", "", "pistol"),
    ("weapon_revolver", "revolver", "R8 Revolver", "", "pistol"),
    ("weapon_mac10", "mac10", "MAC-10", "T", "smg"),
    ("weapon_mp9", "mp9", "MP9", "CT", "smg"),
    ("weapon_mp7", "mp7", "MP7", "", "smg"),
    ("weapon_mp5sd", "mp5sd", "MP5-SD", "", "smg"),
    ("weapon_ump45", "ump45", "UMP-45", "", "smg"),
    ("weapon_p90", "p90", "P90", "", "smg"),
    ("weapon_bizon", "bizon", "PP-Bizon", "", "smg"),
    ("weapon_nova", "nova", "Nova", "", "heavy"),
    ("weapon_xm1014", "xm1014", "XM1014", "", "heavy"),
    ("weapon_sawedoff", "sawedoff", "Sawed-Off", "T", "heavy"),
    ("weapon_mag7", "mag7", "MAG-7", "CT", "heavy"),
    ("weapon_m249", "m249", "M249", "", "heavy"),
    ("weapon_negev", "negev", "Negev", "", "heavy"),
    ("weapon_galilar", "galilar", "Galil AR", "T", "rifle"),
    ("weapon_famas", "famas", "FAMAS", "CT", "rifle"),
    ("weapon_ak47", "ak47", "AK-47", "T", "rifle"),
    ("weapon_m4a1", "m4a1", "M4A4", "CT", "rifle"),
    ("weapon_m4a1_silencer", "m4a1_silencer", "M4A1-S", "CT", "rifle"),
    ("weapon_sg556", "sg556", "SG 553", "T", "rifle"),
    ("weapon_aug", "aug", "AUG", "CT", "rifle"),
    ("weapon_ssg08", "ssg08", "SSG 08", "", "sniper"),
    ("weapon_awp", "awp", "AWP", "", "sniper"),
    ("weapon_g3sg1", "g3sg1", "G3SG1", "T", "sniper"),
    ("weapon_scar20", "scar20", "SCAR-20", "CT", "sniper"),
    ("item_kevlar", "vest", "Chaleco", "", "gear"),
    ("item_assaultsuit", "vesthelm", "Chaleco y casco", "", "gear"),
    ("item_defuser", "defuser", "Kit de desactivación", "CT", "gear"),
    ("weapon_taser", "taser", "Zeus x27", "", "gear"),
    ("weapon_flashbang", "flashbang", "Flash", "", "grenade"),
    ("weapon_smokegrenade", "smokegrenade", "Humo", "", "grenade"),
    ("weapon_hegrenade", "hegrenade", "Granada HE", "", "grenade"),
    ("weapon_molotov", "molotov", "Molotov", "T", "grenade"),
    ("weapon_incgrenade", "incgrenade", "Incendiaria", "CT", "grenade"),
    ("weapon_decoy", "decoy", "Señuelo", "", "grenade"),
]
BY_ID = {c[0]: c for c in CATALOG}

# Precio y recompensa por kill (16 dic 2026, de weapons.vdata_c): solo si no se pueden leer de tu CS2
FALLBACK = {
    "weapon_glock": (200, 300), "weapon_hkp2000": (200, 300), "weapon_usp_silencer": (200, 300),
    "weapon_elite": (300, 300), "weapon_p250": (300, 300), "weapon_tec9": (500, 300), "weapon_fiveseven": (500, 300),
    "weapon_cz75a": (500, 300), "weapon_deagle": (700, 300), "weapon_revolver": (600, 300),
    "weapon_mac10": (1050, 600), "weapon_mp9": (1250, 600), "weapon_mp7": (1400, 600), "weapon_mp5sd": (1400, 600),
    "weapon_ump45": (1200, 600), "weapon_p90": (2350, 300), "weapon_bizon": (1300, 600),
    "weapon_nova": (1050, 900), "weapon_xm1014": (2000, 600), "weapon_sawedoff": (1100, 900), "weapon_mag7": (1300, 900),
    "weapon_m249": (5200, 300), "weapon_negev": (1700, 300),
    "weapon_galilar": (1800, 300), "weapon_famas": (1950, 300), "weapon_ak47": (2700, 300), "weapon_m4a1": (2900, 300),
    "weapon_m4a1_silencer": (2900, 300), "weapon_sg556": (3000, 300), "weapon_aug": (3300, 300),
    "weapon_ssg08": (1700, 300), "weapon_awp": (4750, 100), "weapon_g3sg1": (5000, 300), "weapon_scar20": (5000, 300),
    "item_kevlar": (650, 0), "item_assaultsuit": (1000, 0), "item_defuser": (400, 0), "weapon_taser": (200, 100),
    "weapon_flashbang": (200, 300), "weapon_smokegrenade": (300, 300), "weapon_hegrenade": (300, 300),
    "weapon_molotov": (400, 300), "weapon_incgrenade": (500, 300), "weapon_decoy": (50, 300),
    "weapon_knife": (0, 1500),
}

# Reglas de gamemode_competitive.cfg (las que se usan aquí) por si no se puede leer
RULES = {
    "cash_team_loser_bonus": 1400, "cash_team_loser_bonus_consecutive_rounds": 500, "mp_starting_losses": 1,
    "cash_team_elimination_bomb_map": 3250, "cash_team_terrorist_win_bomb": 3500,
    "cash_team_win_by_defusing_bomb": 3500, "cash_team_win_by_time_running_out_bomb": 3250,
    "cash_team_planted_bomb_but_defused": 600, "cash_player_bomb_planted": 300,
    "mp_maxmoney": 16000, "mp_startmoney": 800, "mp_maxrounds": 24,
    "mp_overtime_maxrounds": 6, "mp_overtime_startmoney": 12500, "ammo_grenade_limit_total": 4,
}
LOSS_STEPS = 4            # el bonus por derrota sube como mucho 4 veces (1400 → 3400 en competitivo)
MODES = {"competitive": "gamemode_competitive.cfg", "premier": "gamemode_competitive.cfg",
         "scrimcomp2v2": "gamemode_competitive2v2.cfg", "wingman": "gamemode_competitive2v2.cfg"}

_lock = threading.Lock()
_cache = {"prices": None, "src": None, "t": 0.0, "rules": {}}


# ------------------------------------------------------------------ precios
def _from_game():
    """{id: (precio, kill)} leídos de weapons.vdata_c, o None si no hay CS2 o falta la herramienta."""
    try:
        from . import visor3d
        if not visor3d.cli_path() or not visor3d._vpk_path():
            return None
        d = visor3d._data_block("scripts/weapons.vdata_c")
    except Exception as e:
        print("[economia] precios del juego:", str(e)[:120])
        return None
    out = {}
    for k, w in (d or {}).items():
        if isinstance(w, dict) and isinstance(w.get("m_nPrice"), int):
            out[k] = (w["m_nPrice"], int(w.get("m_nKillAward") or 0))
    return out if len(out) > 20 else None


def prices():
    """({id: (precio, kill)}, "juego" | "copia"). Lo leído del juego se guarda con la fecha del VPK."""
    with _lock:
        if _cache["prices"] and time.time() - _cache["t"] < 3600:
            return _cache["prices"], _cache["src"]
    stamp = ""
    try:
        from . import visor3d
        stamp = visor3d._vpk_stamp()
    except Exception:
        pass
    saved = None
    try:
        saved = json.loads(db.get_setting("eco_prices") or "null")
    except ValueError:
        pass
    if saved and saved.get("stamp") == stamp and saved.get("p"):
        p, src = {k: tuple(v) for k, v in saved["p"].items()}, "juego"
    else:
        g = _from_game()
        if g:
            db.set_setting("eco_prices", json.dumps({"stamp": stamp, "p": g}))
            p, src = g, "juego"
        elif saved and saved.get("p"):          # CS2 se actualizó pero ahora no se puede leer: lo último leído
            p, src = {k: tuple(v) for k, v in saved["p"].items()}, "juego"
        else:
            p, src = dict(FALLBACK), "copia"
    for k, v in FALLBACK.items():
        p.setdefault(k, v)
    with _lock:
        _cache.update(prices=p, src=src, t=time.time())
    return p, src


def warm_async():
    threading.Thread(target=prices, name="eco-precios", daemon=True).start()


def price(item):
    return prices()[0].get(item, FALLBACK.get(item, (0, 0)))[0]


def kill_award(weapon):
    w = str(weapon or "")
    if not w.startswith(("weapon_", "item_")):
        w = "weapon_" + w
    p = prices()[0]
    if w in p:
        return p[w][1]
    if "knife" in w or "bayonet" in w:
        return 1500
    return 300


def catalog():
    p, src = prices()
    return {"source": src, "items": [
        {"id": i, "buy": b, "name": n, "side": s, "cat": c, "price": p.get(i, FALLBACK.get(i, (0, 0)))[0],
         "kill": p.get(i, FALLBACK.get(i, (0, 0)))[1]} for i, b, n, s, c in CATALOG]}


# ------------------------------------------------------------------ reglas
def rules(mode):
    f = MODES.get(mode or "", "gamemode_competitive.cfg")
    with _lock:
        if f in _cache["rules"]:
            return _cache["rules"][f]
    out = dict(RULES)
    gd = config.cs2_game_dir()
    if gd:
        try:
            txt = (gd / "cfg" / f).read_text(encoding="utf-8", errors="replace")
            for k, v in re.findall(r"^\s*([a-z_0-9]+)\s+\"?(-?\d+(?:\.\d+)?)\"?", txt, re.M):
                if k in out:
                    out[k] = float(v) if "." in v else int(v)
        except OSError:
            pass
    with _lock:
        _cache["rules"][f] = out
    return out


def loss_payout(counter, r):
    """Lo que paga una derrota con el contador de derrotas ya subido (empieza en mp_starting_losses)."""
    steps = max(0, min(LOSS_STEPS, counter - 1))
    return r["cash_team_loser_bonus"] + r["cash_team_loser_bonus_consecutive_rounds"] * steps


def half_bounds(rnd, r):
    """(primera ronda de la mitad, última ronda de la mitad, ¿prórroga?) para la ronda rnd (empieza en 1)."""
    reg = int(r["mp_maxrounds"])
    half = reg // 2
    if rnd <= reg:
        start = 1 if rnd <= half else half + 1
        return start, start + half - 1, False
    ot = int(r["mp_overtime_maxrounds"]) or 6
    oh = max(1, ot // 2)
    k = (rnd - reg - 1) // oh
    start = reg + 1 + k * oh
    return start, start + oh - 1, True


def loss_counter(results, r):
    """Contador de derrotas del equipo tras esas rondas de la mitad (True = ganada), como lo lleva CS2:
    empieza en mp_starting_losses, sube 1 al perder (como mucho LOSS_STEPS + 1) y baja 1 al ganar."""
    c = int(r["mp_starting_losses"])
    for won in results:
        c = max(0, c - 1) if won else min(LOSS_STEPS + 1, c + 1)
    return c


# ------------------------------------------------------------------ recomendación
def _have(weapons):
    """Lo que llevas: arma principal, pistola y granadas (nombres sin «weapon_»)."""
    prim = pist = None
    nades = []
    for w in (weapons or {}).values():
        name = str(w.get("name") or "").replace("weapon_", "")
        t = str(w.get("type") or "").lower()
        if t in ("rifle", "submachine gun", "shotgun", "machine gun", "sniperrifle", "sniper rifle"):
            prim = name
        elif t == "pistol":
            pist = name
        elif t == "grenade":
            nades += [name] * max(1, int(w.get("ammo_reserve") or 1))
    return prim, pist, nades


def _kit(side, rich):
    """Granadas de una compra completa (como mucho 4): humo, molotov/incendiaria y dos flashes; si sobra, HE."""
    fire = "weapon_molotov" if side == "T" else "weapon_incgrenade"
    return ["weapon_smokegrenade", fire, "weapon_flashbang", "weapon_flashbang"] if rich else ["weapon_smokegrenade", "weapon_flashbang"]


def _line(items):
    p = prices()[0]
    return [{"id": i, "name": BY_ID[i][2] if i in BY_ID else i, "price": p.get(i, FALLBACK.get(i, (0, 0)))[0]} for i in items]


def _cost(items):
    return sum(x["price"] for x in _line(items))


def plan(money, side, st, weapons, r):
    """Compras posibles con lo que ya llevas: {"full": [...], "rifle": [...]} con sus precios."""
    prim, _pist, nades = _have(weapons)
    rifle = "weapon_ak47" if side == "T" else "weapon_m4a1_silencer"
    armor = int(st.get("armor") or 0)
    helmet = bool(st.get("helmet"))
    need = []
    if not prim or prim in ("glock", "hkp2000", "usp_silencer"):
        need.append(rifle)
    if armor < 100 or not helmet:
        need.append("item_assaultsuit" if not helmet else "item_kevlar")
    if side == "CT" and not st.get("defusekit"):
        need.append("item_defuser")
    base = list(need)
    room = int(r["ammo_grenade_limit_total"]) - len(nades)
    have = list(nades)
    util = []
    for g in _kit(side, True):
        gname = g.replace("weapon_", "")
        if gname in have:
            have.remove(gname)
            continue
        if room > 0:
            util.append(g)
            room -= 1
    return {"base": base, "util": util, "prim": prim}


def advice(p, me, rounds_rows):
    """Recomendación para tu próxima compra, o None si no aplica. p = último payload de GSI (mapa y ronda);
    me = tus últimos datos (gsi.live["me"]: aunque estés muerto mirando a otro); rounds_rows = rondas guardadas
    de la partida en vivo (num, won) para llevar el contador de derrotas como lo lleva CS2."""
    m = p.get("map") or {}
    mode = m.get("mode")
    if mode not in MODES or not me:
        return None
    pl = me
    st = pl.get("state") or {}
    side = pl.get("team")
    money = st.get("money")
    if side not in ("T", "CT") or money is None:
        return None
    r = rules(mode)
    ct, t = (m.get("team_ct") or {}).get("score", 0) or 0, (m.get("team_t") or {}).get("score", 0) or 0
    played = ct + t
    mine, theirs = (ct, t) if side == "CT" else (t, ct)
    rphase = (p.get("round") or {}).get("phase")         # freezetime | live | over
    nxt = played + 1                                     # la ronda que se compra ahora (o la siguiente)
    buying = rphase in ("freezetime", "over") or m.get("phase") == "warmup"
    h0, h1, ot = half_bounds(nxt, r)
    # Contador de derrotas: tus rondas de esta mitad (las guarda gsi.py al acabar cada una)
    res = {x["num"]: x["won"] for x in rounds_rows if x["won"] is not None}
    have_all = all(n in res for n in range(h0, nxt))
    if have_all:
        counter = loss_counter([bool(res[n]) for n in range(h0, nxt)], r)
    else:   # faltan rondas (la app se abrió tarde): lo que dice CS2 de derrotas seguidas
        team = (m.get("team_ct") if side == "CT" else m.get("team_t")) or {}
        counter = min(LOSS_STEPS + 1, int(r["mp_starting_losses"]) + int(team.get("consecutive_round_losses") or 0))
    pay_loss = loss_payout(min(LOSS_STEPS + 1, counter + 1), r)
    win_cash = r["cash_team_elimination_bomb_map"]
    maxm = int(r["mp_maxmoney"])
    reg = int(r["mp_maxrounds"])
    to_win = reg // 2 + 1
    last_of_half = nxt == h1
    pistol = nxt == h0 and not ot
    # Bola de partido: si la pierdes, se acaba (o la gana el rival); en la prórroga, si el rival gana la mitad
    if ot:
        oh = h1 - h0 + 1
        ot_len = 2 * oh
        k = (nxt - reg - 1) // ot_len
        need = reg // 2 + k * oh + oh // 2 + 1         # victorias para ganar esta prórroga
        their_point = theirs + 1 >= need
    else:
        their_point = theirs + 1 >= to_win
    w = plan(money, side, st, pl.get("weapons"), r)
    base_cost = _cost(w["base"])
    full_cost = base_cost + _cost(w["util"])
    _, pist, _ = _have(pl.get("weapons"))

    # Siendo T, si perdéis porque se acaba el tiempo y sigues vivo, CS2 no te paga nada (ni el bonus de derrota).
    # Con la bomba ya plantada la ronda no acaba por tiempo, así que ese caso no aplica.
    bomb = (p.get("round") or {}).get("bomb")
    time_zero = side == "T" and not (not buying and bomb == "planted")

    def after(spent):
        left = max(0, money - spent)
        d = {"loss": min(maxm, left + pay_loss), "win": min(maxm, left + win_cash)}
        if time_zero:
            d["time"] = min(maxm, left)
        return d

    out = {"money": money, "side": side, "round": nxt, "buying": buying, "pay_loss": pay_loss,
           "loss_counter": counter, "win_cash": win_cash, "full_cost": full_cost, "base_cost": base_cost,
           "items": [], "kind": None, "why": "", "next": None, "half_end": h1, "ot": ot,
           "plant_bonus": r["cash_team_planted_bomb_but_defused"] if side == "T" else 0}
    if not buying:
        # Ronda en juego: qué tendrás la siguiente según acabe
        nh0, _nh1, _ = half_bounds(nxt + 1, r)
        if nh0 == nxt + 1:                               # cambio de lado o prórroga: el dinero se reinicia
            out.update(kind="info", why="reset", next=None)
        else:
            out.update(kind="info", why="next", next=after(0))
        return out
    if pistol:
        out.update(kind="pistol", items=_line(["item_kevlar"] if side == "T" else ["item_kevlar"]),
                   why="pistol", alt=_line(["weapon_p250", "weapon_flashbang", "weapon_smokegrenade"] if side == "T"
                                           else ["item_defuser", "weapon_flashbang", "weapon_smokegrenade"]))
        return out
    if last_of_half or their_point:
        items = w["base"] + w["util"]
        if money < full_cost:                            # no llega a todo: lo mejor que se pueda
            items = _best(money, side, w)
        out.update(kind="all", why="match_point" if their_point else "half_end", items=_line(items))
        return out
    nxt_full = after(full_cost)
    if money >= full_cost:
        out.update(kind="full", items=_line(w["base"] + w["util"]), why="ok_after" if nxt_full["loss"] >= full_cost else "risky",
                   next=nxt_full)
        return out
    if money >= base_cost and w["base"]:
        n2 = after(base_cost)
        out.update(kind="light", items=_line(w["base"]), why="ok_after" if n2["loss"] >= base_cost else "risky", next=n2)
        return out
    if not w["base"]:                                    # ya llevas arma y chaleco: solo granadas
        out.update(kind="full", items=_line(_fit(money, w["util"])), why="kept", next=after(_cost(_fit(money, w["util"]))))
        return out
    # No llega a rifle y chaleco
    save = after(0)
    rounds_left = h1 - nxt
    if save["loss"] >= full_cost or rounds_left >= 3:
        out.update(kind="eco", why="eco_full" if save["loss"] >= full_cost else "eco_wait", items=[], next=save)
        return out
    out.update(kind="force", why="force", items=_line(_best(money, side, w)), next=after(_cost(_best(money, side, w))))
    return out


def _fit(money, items):
    out, left = [], money
    for i in items:
        c = price(i)
        if c <= left:
            out.append(i)
            left -= c
    return out


def _best(money, side, w):
    """Lo mejor que se puede comprar con poco: chaleco, un subfusil o pistola buena y algo de granadas."""
    left = money
    out = []
    armor = "item_assaultsuit" if "item_assaultsuit" in w["base"] else ("item_kevlar" if "item_kevlar" in w["base"] else None)
    rifle_need = any(i in w["base"] for i in ("weapon_ak47", "weapon_m4a1_silencer"))
    if rifle_need:
        for g in (["weapon_galilar"] if side == "T" else ["weapon_famas"]) + (["weapon_mac10"] if side == "T" else ["weapon_mp9"]):
            if price(g) + (price("item_kevlar") if armor else 0) <= left:
                out.append(g)
                left -= price(g)
                break
    if armor:
        a = armor if price(armor) <= left else ("item_kevlar" if price("item_kevlar") <= left else None)
        if a:
            out.append(a)
            left -= price(a)
    if not out and price("weapon_p250") <= left:
        out.append("weapon_p250")
        left -= price("weapon_p250")
    for g in ("weapon_flashbang", "weapon_smokegrenade"):
        if price(g) <= left:
            out.append(g)
            left -= price(g)
    return out
