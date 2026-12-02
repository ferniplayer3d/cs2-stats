"""Simula una partida de CS2 enviando datos GSI a la app (para probarla sin jugar).

Envía lo mismo que CS2 en una partida real: marcador, tus stats, tu posición y la
munición del arma. Para que el recorrido sea creíble reutiliza tu camino real en
una de tus demos de Mirage (si no hay, se mueve por puntos fijos).

Uso: python tools/simular_gsi.py [--rapido | --lento] [--espectar] [--puerto=3031]
--espectar: tras cada muerte envía datos de un compañero (como al observarle), que no deben contar.
La partida simulada se puede borrar luego desde la app.
"""
import json
import random
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = (ROOT / "data" / "gsi_token.txt").read_text().strip()
PORT = next((a.split("=")[1] for a in sys.argv if a.startswith("--puerto=")), "3030")
URL = f"http://127.0.0.1:{PORT}/gsi"
ME = "76561190000000001"
DELAY = 0.01 if "--rapido" in sys.argv else 0.35 if "--lento" in sys.argv else 0.08
ESPECTAR = "--espectar" in sys.argv   # al morir, manda también datos del compañero observado
MAP = "de_mirage"
POS_X, POS_Y, SCALE = -3230, 1713, 5.0  # resource/overviews/de_mirage.txt


def routes():
    """Caminos reales (coordenadas del juego) por ronda, sacados de tus demos de Mirage."""
    try:
        con = sqlite3.connect(ROOT / "data" / "cs2stats.db")
        for (mid, me, data) in con.execute(
                "SELECT s.match_id, m.my_steamid, s.data FROM match_spatial s JOIN matches m ON m.id=s.match_id "
                "WHERE m.map=? ORDER BY m.played_at DESC", (MAP,)):
            pos = [p for p in json.loads(data).get("positions", []) if p["p"] == me]
            by_round = {}
            for p in pos:
                by_round.setdefault(p["r"], []).append((p["x"] * SCALE + POS_X, POS_Y - p["y"] * SCALE, -160.0))
            out = [r for r in by_round.values() if len(r) >= 4]
            if out:
                return out
    except Exception:
        pass
    return [[(-300, -1200, -160), (-600, -1500, -160), (-900, -2000, -160), (-1300, -2100, -160)]]


def send(mp, rnd, player):
    body = {"provider": {"name": "Counter-Strike 2", "appid": 730, "steamid": ME},
            "map": mp, "round": rnd, "player": player, "auth": {"token": TOKEN}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()
    time.sleep(DELAY)


def main():
    random.seed(11)
    paths = routes()
    mine = theirs = 0
    stats = {"kills": 0, "assists": 0, "deaths": 0, "mvps": 0, "score": 0}
    team = "CT"
    clip = 30
    cash = {"m": 16000, "earned": 0, "spent": 0}  # calentamiento con 16000; luego 800 por mitad

    def money(delta):
        """Aplica un cambio de dinero y lo apunta en lo que la app debería registrar."""
        new = max(0, min(16000, cash["m"] + delta))
        cash["earned" if new > cash["m"] else "spent"] += abs(new - cash["m"])
        cash["m"] = new

    def mp(phase):
        ct, t = (mine, theirs) if team == "CT" else (theirs, mine)  # el marcador sigue al equipo
        return {"mode": "competitive", "name": MAP, "phase": phase, "round": mine + theirs,
                "team_ct": {"score": ct}, "team_t": {"score": t}}

    def pl(pos, rk=0, hs=0, hp=100):
        return {"steamid": ME, "name": "Simulado", "team": team, "activity": "playing",
                "position": "%.2f, %.2f, %.2f" % pos, "forward": "1.0, 0.0, 0.0",
                "state": {"health": hp, "armor": 100, "money": cash["m"], "round_kills": rk, "round_killhs": hs},
                "weapons": {"weapon_0": {"name": "weapon_knife", "state": "holstered"},
                            "weapon_1": {"name": "weapon_ak47", "ammo_clip": clip, "ammo_clip_max": 30, "state": "active"}},
                "match_stats": dict(stats)}

    def mate(pos, money_):
        """Un compañero (otro steamid) con su propio dinero, como cuando le observas estando muerto."""
        return {"steamid": "76561190000000002", "name": "Compañero", "team": team, "activity": "playing",
                "position": "%.2f, %.2f, %.2f" % pos, "forward": "1.0, 0.0, 0.0",
                "state": {"health": 100, "armor": 100, "money": money_, "round_kills": 3, "round_killhs": 2},
                "weapons": {"weapon_1": {"name": "weapon_awp", "ammo_clip": 3, "ammo_clip_max": 5, "state": "active"}},
                "match_stats": {"kills": 40, "assists": 2, "deaths": 1, "mvps": 9, "score": 99}}

    send(mp("warmup"), {"phase": "warmup"}, pl(paths[0][0]))
    cash["m"] = 800  # empieza la partida (reinicio: no cuenta)
    while max(mine, theirs) < 13:
        if mine + theirs == 12:
            team = "T"
            cash["m"] = 800  # descanso: cambio de lado y reinicio (no cuenta)
        path = paths[(mine + theirs) % len(paths)]
        clip = 30
        send(mp("live"), {"phase": "freezetime"}, pl(path[0]))
        buy = min(cash["m"], random.choice([0, 650, 1050, 2700, 3700, 4750]))
        if buy:
            money(-buy)  # compras en el tiempo de compra
            send(mp("live"), {"phase": "freezetime"}, pl(path[0]))
        rk = hs = 0
        kill_at = set(random.sample(range(1, len(path)), k=min(len(path) - 1, random.randint(0, 3))))
        died = random.random() < .55
        for i, pos in enumerate(path):
            if i in kill_at:
                clip = max(0, clip - random.randint(2, 7))  # disparos antes de la kill
                rk += 1; hs += random.random() < .4
                stats["kills"] += 1; stats["score"] += 2
                money(300)  # recompensa por kill
            send(mp("live"), {"phase": "live"}, pl(pos, rk, hs))
        if died:
            stats["deaths"] += 1
            send(mp("live"), {"phase": "live"}, pl(path[-1], rk, hs, 0))
            if ESPECTAR:  # muerto: CS2 manda los datos del compañero al que miras (no deben contar)
                for mate_money in (random.randint(0, 16000) for _ in range(3)):
                    send(mp("live"), {"phase": "live"}, mate(path[-1], mate_money))
        win = random.random() < .55
        winner = team if win else ("T" if team == "CT" else "CT")
        if win: mine += 1
        else: theirs += 1
        phase = "gameover" if max(mine, theirs) >= 13 else "live"
        if phase == "live":
            money(3250 if win else 1400)  # recompensa de ronda (en la última no hay)
        send(mp(phase), {"phase": "over", "win_team": winner}, pl(path[-1], rk, hs, 0 if died else 80))
    print("Partida simulada terminada (tú - rival):", mine, "-", theirs)
    print(f"Dinero esperado: ganado {cash['earned']} · gastado {cash['spent']}")


if __name__ == "__main__":
    main()
