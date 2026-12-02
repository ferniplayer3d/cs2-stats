"""Consulta al Game Coordinator de CS2 a través de tu cliente de Steam abierto.

Usa steam_api64.dll de tu propia instalación de CS2 y tu sesión de Steam ya iniciada:
no pide usuario ni contraseña. Es lo mismo que hace la pestaña «Tus partidas» de CS2.

Se ejecuta en un proceso aparte (python -m cs2stats.steamgc recent | full ...) para que
la conexión con Steam se abra y se cierre limpia, y devuelve JSON por stdout.

IMPORTANTE: no usarlo con CS2 abierto (ambos competirían por la misma sesión del GC).
"""
import ctypes
import json
import os
import struct
import sys
import time

from . import proto
from .config import cs2_game_dir

APPID = 730
PROTO_FLAG = 0x80000000
MSG_CLIENT_HELLO = 4006
MSG_CLIENT_WELCOME = 4004
MSG_MATCH_LIST = 9139
MSG_REQ_RECENT_GAMES = 9141
MSG_REQ_FULL_GAME_INFO = 9147
GC_OK, GC_NO_MESSAGE = 0, 1


class SteamGC:
    def __init__(self):
        d = cs2_game_dir()
        if not d:
            raise RuntimeError("No encuentro CS2")
        dll = d.parent / "bin" / "win64" / "steam_api64.dll"
        os.environ["SteamAppId"] = os.environ["SteamGameId"] = str(APPID)
        self.api = ctypes.CDLL(str(dll))
        a = self.api
        err = ctypes.create_string_buffer(1024)
        if hasattr(a, "SteamAPI_InitFlat"):
            a.SteamAPI_InitFlat.restype = ctypes.c_int
            ok = a.SteamAPI_InitFlat(err) == 0
        else:
            a.SteamAPI_Init.restype = ctypes.c_bool
            ok = a.SteamAPI_Init()
        if not ok:
            raise RuntimeError("No se pudo conectar con Steam (¿está abierto y con sesión iniciada?) "
                               + err.value.decode(errors="ignore"))
        a.SteamAPI_GetHSteamUser.restype = ctypes.c_int32
        a.SteamInternal_FindOrCreateUserInterface.restype = ctypes.c_void_p
        a.SteamInternal_FindOrCreateUserInterface.argtypes = [ctypes.c_int32, ctypes.c_char_p]
        user = a.SteamAPI_GetHSteamUser()
        self.gc = a.SteamInternal_FindOrCreateUserInterface(user, b"SteamGameCoordinator001")
        if not self.gc:
            raise RuntimeError("Steam no dio acceso al Game Coordinator")
        vt = ctypes.cast(ctypes.cast(self.gc, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        self._send = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)(vt[0])
        self._avail = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))(vt[1])
        self._retrieve = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
                                          ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32))(vt[2])
        a.SteamAPI_SteamUser_v023.restype = ctypes.c_void_p
        a.SteamAPI_ISteamUser_GetSteamID.restype = ctypes.c_uint64
        a.SteamAPI_ISteamUser_GetSteamID.argtypes = [ctypes.c_void_p]
        self.steamid = a.SteamAPI_ISteamUser_GetSteamID(a.SteamAPI_SteamUser_v023())

    def close(self):
        try:
            self.api.SteamAPI_Shutdown()
        except Exception:
            pass

    def send(self, msg, body=b""):
        t = msg | PROTO_FLAG
        buf = struct.pack("<II", t, 0) + body
        r = self._send(self.gc, t, buf, len(buf))
        if r != GC_OK:
            raise RuntimeError(f"El GC rechazó el mensaje {msg} (código {r})")

    def wait(self, want, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            self.api.SteamAPI_RunCallbacks()
            size = ctypes.c_uint32()
            while self._avail(self.gc, ctypes.byref(size)):
                t = ctypes.c_uint32()
                buf = ctypes.create_string_buffer(size.value)
                got = ctypes.c_uint32()
                if self._retrieve(self.gc, ctypes.byref(t), buf, size.value, ctypes.byref(got)) != GC_OK:
                    break
                raw = buf.raw[:got.value]
                msg = t.value & ~PROTO_FLAG
                if len(raw) >= 8 and struct.unpack_from("<I", raw)[0] == t.value:
                    hlen = struct.unpack_from("<I", raw, 4)[0]
                    raw = raw[8 + hlen:]
                if msg == want:
                    return raw
            time.sleep(0.1)
        raise TimeoutError(f"El Game Coordinator no respondió (esperaba {want})")

    def client_version(self):
        """ClientVersion de game/csgo/steam.inf: el GC rechaza el saludo sin ella (error 4)."""
        try:
            txt = (cs2_game_dir() / "steam.inf").read_text(errors="ignore")
            return int(next(l.split("=")[1] for l in txt.splitlines() if l.startswith("ClientVersion=")))
        except Exception:
            return 0

    def hello(self):
        ver = self.client_version()
        for _ in range(3):
            self.send(MSG_CLIENT_HELLO, proto.encode({1: ver}))
            try:
                self.wait(MSG_CLIENT_WELCOME, timeout=8)
                return
            except TimeoutError:
                continue
        raise TimeoutError("El Game Coordinator de CS2 no respondió al saludo")

    def _matches(self, raw):
        return [proto.match_info(m) for m in proto.decode(raw).get(4, [])]

    def recent_games(self):
        self.send(MSG_REQ_RECENT_GAMES, proto.encode({1: self.steamid & 0xFFFFFFFF}))
        return self._matches(self.wait(MSG_MATCH_LIST))

    def full_game_info(self, matchid, outcomeid, token):
        self.send(MSG_REQ_FULL_GAME_INFO, proto.encode({1: matchid, 2: outcomeid, 3: token}))
        return self._matches(self.wait(MSG_MATCH_LIST))


def _raw_match_infos(raw):
    return [m.hex() for m in proto.decode(raw).get(4, [])]


def main(argv):
    out = {"ok": False}
    gc = None
    try:
        gc = SteamGC()
        out["steamid"] = str(gc.steamid)
        gc.hello()
        raws = []
        if argv[0] == "recent":
            gc.send(MSG_REQ_RECENT_GAMES, proto.encode({1: gc.steamid & 0xFFFFFFFF}))
            raws.append(gc.wait(MSG_MATCH_LIST))
        else:
            nums = [int(x) for x in argv[1:]]
            for i in range(0, len(nums) - 2, 3):  # tríos matchid outcomeid token
                gc.send(MSG_REQ_FULL_GAME_INFO, proto.encode({1: nums[i], 2: nums[i + 1], 3: nums[i + 2]}))
                try:
                    raws.append(gc.wait(MSG_MATCH_LIST, timeout=10))
                except TimeoutError:
                    continue
        out["matches"] = [dict(proto.match_info(bytes.fromhex(h)), raw=h) for raw in raws for h in _raw_match_infos(raw)]
        out["ok"] = True
    except Exception as e:
        out["error"] = str(e)
    finally:
        if gc:
            gc.close()
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1:] or ["recent"])
