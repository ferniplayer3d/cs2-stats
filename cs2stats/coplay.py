"""Jugadores con los que acabas de jugar, según tu cliente de Steam («jugadores recientes»).

CS2 se los apunta a Steam al entrar en la partida (comprobado el 5 dic 2026: en una partida empezada a las
04:23, a las 04:26 ya estaban 7 jugadores con horas de 04:23:19 a 04:25:02). GSI no manda a los demás
jugadores en matchmaking, así que es la forma de verlos en vivo.

Usa steam_api64.dll de tu CS2 y tu sesión de Steam, solo la interfaz de amigos (ISteamFriends): no toca el
Game Coordinator, ni la memoria ni los archivos de CS2. Se ejecuta en un proceso aparte (python -m
cs2stats.coplay) que devuelve JSON por stdout:
- al empezar una partida (gsi._new_match), 3 minutos leyendo cada segundo con una sola conexión
  («watch 180»), y cada lectura se guarda en la partida (sospecha.remember_steam);
- después, solo cuando se abre o refresca la lista de jugadores, como mucho una vez cada 2 minutos.
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_S = 120
_cache = {"t": 0, "data": None}
_lock = threading.Lock()


class _Session:
    """Una conexión con Steam abierta; read() se puede llamar muchas veces (la lista se actualiza sola)."""

    def __init__(self):
        self.a, self.fr, self.fns, self.me = _open()

    def read(self):
        a, fr = self.a, self.fr
        cnt, get, tm, gm = self.fns
        a.SteamAPI_RunCallbacks()
        out = []
        for i in range(cnt(fr)):
            s = get(fr, i)
            if gm(fr, s) == 730:
                out.append({"steamid": str(s), "t": tm(fr, s)})
        return {"ok": True, "me": self.me, "players": out}

    def close(self):
        self.a.SteamAPI_Shutdown()


def _open():
    from .config import cs2_game_dir
    d = cs2_game_dir()
    if not d:
        raise RuntimeError("No encuentro CS2")
    dll = d.parent / "bin" / "win64" / "steam_api64.dll"
    os.environ["SteamAppId"] = os.environ["SteamGameId"] = "730"
    a = ctypes.CDLL(str(dll))
    err = ctypes.create_string_buffer(1024)
    a.SteamAPI_InitFlat.restype = ctypes.c_int
    if a.SteamAPI_InitFlat(err) != 0:
        raise RuntimeError("No se pudo conectar con Steam (¿está abierto?) " + err.value.decode(errors="ignore"))
    try:
        raw = dll.read_bytes()
        acc = next(n for n in ("SteamAPI_SteamFriends_v018", "SteamAPI_SteamFriends_v017") if n.encode() in raw)
        f = getattr(a, acc)
        f.restype = ctypes.c_void_p
        fr = f()
        cnt = a.SteamAPI_ISteamFriends_GetCoplayFriendCount
        cnt.argtypes, cnt.restype = [ctypes.c_void_p], ctypes.c_int
        get = a.SteamAPI_ISteamFriends_GetCoplayFriend
        get.argtypes, get.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_uint64
        tm = a.SteamAPI_ISteamFriends_GetFriendCoplayTime
        tm.argtypes, tm.restype = [ctypes.c_void_p, ctypes.c_uint64], ctypes.c_int
        gm = a.SteamAPI_ISteamFriends_GetFriendCoplayGame
        gm.argtypes, gm.restype = [ctypes.c_void_p, ctypes.c_uint64], ctypes.c_uint32
        me = a.SteamAPI_ISteamUser_GetSteamID
        a.SteamAPI_SteamUser_v023.restype = ctypes.c_void_p
        me.argtypes, me.restype = [ctypes.c_void_p], ctypes.c_uint64
        return a, fr, (cnt, get, tm, gm), str(me(a.SteamAPI_SteamUser_v023()))
    except Exception:
        a.SteamAPI_Shutdown()
        raise


def recent(force=False):
    """{"ok", "me", "players": [{"steamid", "t"}]} (guardado 2 min)."""
    with _lock:
        if not force and _cache["data"] and time.time() - _cache["t"] < CACHE_S:
            return _cache["data"]
        try:
            r = subprocess.run([sys.executable, "-m", "cs2stats.coplay"], cwd=str(ROOT), capture_output=True,
                               text=True, timeout=30, creationflags=0x08000000)
            data = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception as e:
            data = {"ok": False, "error": str(e)[:200]}
        if data.get("ok"):
            _cache.update(t=time.time(), data=data)
        return data


# ---- Lectura seguida al empezar una partida -------------------------------------------------------------
# Steam apunta a los jugadores en tandas uno o dos minutos después de entrar. Durante los 3 primeros minutos
# se lee cada segundo con UNA sola conexión (no 180 aperturas) y cada lectura se guarda en la partida.
_burst = {"proc": None, "match": None}


def start_burst(match_id, seconds=180):
    def run():
        from . import sospecha
        try:
            p = subprocess.Popen([sys.executable, "-m", "cs2stats.coplay", "watch", str(seconds)], cwd=str(ROOT),
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                 creationflags=0x08000000)
        except OSError as e:
            print("[coplay]", e)
            return
        _burst.update(proc=p, match=match_id)
        try:
            for line in p.stdout:
                if not line.startswith("{"):
                    continue            # steam_api escribe sus propias líneas
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("ok"):
                    with _lock:
                        _cache.update(t=time.time(), data=data)
                    try:
                        sospecha.remember_steam(match_id, data)
                    except Exception as e:
                        print("[coplay] guardar:", e)
        finally:
            p.wait()
            _burst.update(proc=None, match=None)
    old = _burst.get("proc")
    if old and old.poll() is None:
        if _burst.get("match") == match_id:
            return
        old.terminate()
    threading.Thread(target=run, daemon=True, name="coplay-burst").start()


def bursting(match_id):
    p = _burst.get("proc")
    return bool(p and p.poll() is None and _burst.get("match") == match_id)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "watch":
        end = time.time() + float(sys.argv[2])
        try:
            s = _Session()
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)
            return
        try:
            while time.time() < end:
                print(json.dumps(s.read()), flush=True)
                time.sleep(1)
        finally:
            s.close()
        return
    try:
        s = _Session()
        try:
            out = s.read()
        finally:
            s.close()
    except Exception as e:
        out = {"ok": False, "error": str(e)}
    print(json.dumps(out))


if __name__ == "__main__":
    main()
