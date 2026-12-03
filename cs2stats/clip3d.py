"""Clips 3D: tus jugadas tal como se ven en el juego, grabadas con OBS.

Cómo funciona (y por qué es seguro para VAC):
- CS2 se abre por Steam con la opción oficial `-netconport`, que deja mandar comandos de consola por
  una conexión local (127.0.0.1). No se usa `-insecure`, no se inyecta nada y no se toca la memoria ni
  los archivos del juego. Los comandos son los mismos que escribirías en la consola para ver una demo:
  `playdemo`, `demo_gototick`, `demo_pause`/`demo_resume` y `spec_player`.
- Solo con CS2 cerrado (la app lo abre preparado) o abierto por la propia app. Si estás en una partida,
  no hace nada. Nunca cierra CS2 a la fuerza.
- OBS graba por su conexión para programas (obs-websocket, ya incluido en OBS 28 o superior).
  La contraseña se lee del archivo de configuración de OBS de este PC y no sale de él.
"""
import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import clipenc, config, db, gsi, procs

NETCON_PORT = 29021            # puerto local de la consola de CS2 (solo 127.0.0.1)
TICKRATE = 64
SCENE = "CS2 FerniPlayer"      # escena de OBS que la app crea (si no existe) con la captura de CS2
CS2_WINDOW = "Counter-Strike 2:SDL_app:cs2.exe"
STEAM_OFFSET = 76561197960265728
NO_WINDOW = 0x08000000
LOG = config.DATA_DIR / "clips" / "clip3d.log"

_job = None
_job_lock = threading.Lock()
_launched_cs2 = False          # CS2 lo abrió esta app (con la consola local activada)


def _log(*a):
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError:
        pass


# ================================================================ OBS (obs-websocket 5)
def obs_dir():
    for k in (r"SOFTWARE\OBS Studio", r"SOFTWARE\WOW6432Node\OBS Studio"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, k) as h:
                p = Path(winreg.QueryValueEx(h, "")[0])
                if (p / "bin" / "64bit" / "obs64.exe").is_file():
                    return p
        except OSError:
            pass
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "obs-studio"
    return p if (p / "bin" / "64bit" / "obs64.exe").is_file() else None


def obs_ws_config():
    """Ajustes del servidor WebSocket de OBS (de su archivo de este PC). La contraseña no se devuelve a la página."""
    f = Path(os.environ.get("APPDATA", "")) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"
    try:
        j = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {"enabled": bool(j.get("server_enabled")), "port": int(j.get("server_port") or 4455),
            "auth": bool(j.get("auth_required")), "password": j.get("server_password") or ""}


class ObsError(Exception):
    pass


class Obs:
    """Cliente mínimo de obs-websocket 5 (sin librerías externas)."""

    def __init__(self, port, password="", timeout=5):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                        "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.s.recv(4096)
            if not c:
                raise ObsError("OBS cerró la conexión")
            head += c
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ObsError("OBS no aceptó la conexión")
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        hello = self._recv_json()
        ident = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = (hello.get("d") or {}).get("authentication")
        if auth:
            if not password:
                raise ObsError("OBS pide contraseña y no la encuentro")
            secret = base64.b64encode(hashlib.sha256((password + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        self._send_json({"op": 1, "d": ident})
        r = self._recv_json()
        if r.get("op") != 2:
            raise ObsError("OBS rechazó la contraseña")

    # -- tramas WebSocket (el cliente enmascara lo que envía)
    def _send_json(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(data)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.s.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        while len(self.buf) < n:
            c = self.s.recv(65536)
            if not c:
                raise ObsError("OBS cerró la conexión")
            self.buf += c
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_json(self):
        msg = b""
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(n)
            op = b0 & 0x0F
            if op == 8:
                raise ObsError("OBS cerró la conexión")
            if op == 9:  # ping → pong
                self.s.sendall(bytes([0x8A, 0x80 | len(payload)]) + b"\0\0\0\0" + payload)
                continue
            if op in (0, 1, 2):
                msg += payload
                if b0 & 0x80:
                    return json.loads(msg)

    def call(self, rtype, data=None, ok_codes=(100,)):
        rid = uuid.uuid4().hex
        req = {"requestType": rtype, "requestId": rid}
        if data:
            req["requestData"] = data
        self._send_json({"op": 6, "d": req})
        while True:
            r = self._recv_json()
            d = r.get("d") or {}
            if r.get("op") == 7 and d.get("requestId") == rid:
                st = d.get("requestStatus") or {}
                if st.get("code") not in ok_codes:
                    raise ObsError(f"{rtype}: {st.get('comment') or st.get('code')}")
                return d.get("responseData") or {}

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def obs_connect(timeout=5):
    cfg = obs_ws_config()
    if not cfg:
        raise ObsError("No encuentro la configuración de OBS (¿está instalado?)")
    return Obs(cfg["port"], cfg["password"] if cfg["auth"] else "", timeout)


def ensure_scene(obs):
    """La escena «CS2 FerniPlayer» con la captura del juego (se crea una vez; tu escena normal no se toca)."""
    scenes = {s["sceneName"] for s in obs.call("GetSceneList").get("scenes", [])}
    if SCENE not in scenes:
        obs.call("CreateScene", {"sceneName": SCENE})
        obs.call("CreateInput", {"sceneName": SCENE, "inputName": "CS2 (juego)", "inputKind": "game_capture",
                                 "inputSettings": {"capture_mode": "window", "window": CS2_WINDOW,
                                                   "priority": 2, "capture_cursor": False},
                                 "sceneItemEnabled": True}, ok_codes=(100, 601))
        return True
    return False


# ================================================================ CS2 (consola local por -netconport)
class NetCon:
    def __init__(self, port=NETCON_PORT, timeout=3):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.s.settimeout(0.5)
        self.lines = []
        self.lock = threading.Lock()
        self.alive = True
        threading.Thread(target=self._reader, daemon=True, name="cs2-netcon").start()

    def _reader(self):
        buf = b""
        while self.alive:
            try:
                c = self.s.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not c:
                break
            buf += c
            *done, buf = buf.split(b"\n")
            with self.lock:
                for ln in done:
                    t = ln.decode("utf-8", "replace").strip()
                    if t:
                        self.lines.append(t)
                del self.lines[:-2000]
        self.alive = False

    def send(self, *cmds):
        for c in cmds:
            _log("cs2>", c)
            self.s.sendall((c + "\n").encode("utf-8"))

    def mark(self):
        with self.lock:
            return len(self.lines)

    def since(self, i):
        with self.lock:
            return self.lines[i:]

    def sync(self, timeout=10):
        """Espera a que CS2 procese lo enviado (responde a un «echo» cuando ejecuta su cola de comandos)."""
        tag = "fpsync_" + uuid.uuid4().hex[:8]
        i = self.mark()
        self.send(f"echo {tag}")
        t = time.time()
        while time.time() - t < timeout:
            if any(tag in ln for ln in self.since(i)):
                return True
            if not self.alive:
                raise RuntimeError("Se cerró la conexión con CS2")
            time.sleep(0.1)
        return False

    def close(self):
        self.alive = False
        try:
            self.s.close()
        except OSError:
            pass


def _port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def cs2_exe():
    d = config.cs2_game_dir()
    exe = d.parent / "bin" / "win64" / "cs2.exe" if d else None
    return exe if exe and exe.is_file() else None


def in_match():
    """¿Estás jugando una partida ahora? (datos en vivo de CS2 de hace menos de 1 min, con mapa y siendo tú)."""
    p, last = gsi.live.get("payload") or {}, gsi.live.get("last")
    if not p or not last:
        return False
    try:
        from datetime import datetime
        if (datetime.now() - datetime.fromisoformat(last)).total_seconds() > 60:
            return False
    except ValueError:
        return False
    me = str((p.get("provider") or {}).get("steamid") or "")
    pl = p.get("player") or {}
    return bool(p.get("map")) and me and str(pl.get("steamid")) == me and pl.get("activity") != "menu" \
        and not (_job and _job.get("state") == "running")


def check():
    """Estado de lo necesario para grabar (para la página)."""
    od = obs_dir()
    cfg = obs_ws_config()
    names = procs.process_names()
    obs_running = "obs64.exe" in names
    out = {"obs": {"installed": bool(od), "running": obs_running, "ws_enabled": bool(cfg and cfg["enabled"]),
                   "port": cfg["port"] if cfg else 4455, "ok": False, "error": None, "version": None},
           # la consola solo puede estar abierta si CS2 lo está (probar un puerto cerrado tarda ~0,4 s en Windows)
           "cs2": {"installed": bool(cs2_exe()), "running": "cs2.exe" in names,
                   "console": "cs2.exe" in names and _port_open(NETCON_PORT), "in_match": in_match()},
           "steam": "steam.exe" in names,
           "ffmpeg": bool(clipenc.ffmpeg_path()),
           "demos": [r["id"] for r in db.q("SELECT id, demo_file FROM matches WHERE demo_file IS NOT NULL")
                     if Path(r["demo_file"]).exists()],
           "job": status()}
    if obs_running and out["obs"]["ws_enabled"]:
        try:
            o = obs_connect(timeout=2)
            try:
                v = o.call("GetVersion")
                out["obs"]["version"] = v.get("obsVersion")
                out["obs"]["ok"] = True
            finally:
                o.close()
        except (OSError, ObsError) as e:
            out["obs"]["error"] = str(e)
    return out


# ================================================================ el trabajo de grabación
def status():
    j = _job
    if not j:
        return None
    return {k: j.get(k) for k in ("id", "state", "step", "i", "n", "pct", "error", "name", "path", "size", "seconds")}


def _set(**kw):
    _job.update(kw)
    if "step" in kw:
        _log("··", kw["step"])


def _check_cancel():
    if _job.get("cancel"):
        raise _Cancelled()


class _Cancelled(Exception):
    pass


def _sleep(sec):
    t = time.time()
    while time.time() - t < sec:
        _check_cancel()
        gsi.ignore_until(time.time() + 30)   # mientras se ve la demo, CS2 manda datos en vivo: no son una partida
        time.sleep(0.1)


def _open_obs():
    od = obs_dir()
    if not od:
        raise RuntimeError("OBS Studio no está instalado")
    cfg = obs_ws_config()
    if not cfg or not cfg["enabled"]:
        raise RuntimeError("Activa en OBS: Herramientas → Configuración del servidor WebSocket → «Habilitar servidor WebSocket»")
    if "obs64.exe" not in procs.process_names():
        _set(step="Abriendo OBS…")
        bindir = od / "bin" / "64bit"
        subprocess.Popen([str(bindir / "obs64.exe"), "--minimize-to-tray", "--disable-shutdown-check"],
                         cwd=str(bindir), creationflags=0x00000008 | 0x00000200)   # DETACHED + NEW_PROCESS_GROUP
    t = time.time()
    while True:
        try:
            return obs_connect(timeout=3)
        except (OSError, ObsError) as e:
            if isinstance(e, ObsError) and "contraseña" in str(e):
                raise RuntimeError(str(e))
            if time.time() - t > 40:
                raise RuntimeError("OBS no responde por WebSocket: " + str(e))
            _sleep(1)


def _open_cs2():
    """Conecta con la consola local de CS2; si CS2 está cerrado, lo abre por Steam preparado para ello."""
    global _launched_cs2
    if _port_open(NETCON_PORT):
        return NetCon()
    if procs.is_running("cs2.exe"):
        raise RuntimeError("CS2 ya está abierto sin la consola para la app. Ciérralo tú y vuelve a pulsar: "
                           "la app lo abrirá preparado (no lo cierro yo).")
    sp = config.steam_path()
    if not sp or not (sp / "steam.exe").is_file():
        raise RuntimeError("No encuentro Steam")
    _set(step="Abriendo CS2 (tarda un poco la primera vez)…")
    subprocess.Popen([str(sp / "steam.exe"), "-applaunch", "730", "-netconport", str(NETCON_PORT), "-novid"],
                     creationflags=0x00000008 | 0x00000200)
    _launched_cs2 = True
    t = time.time()
    while not _port_open(NETCON_PORT):
        if time.time() - t > 180:
            raise RuntimeError("CS2 no abrió su consola local. Si Steam mostró un aviso sobre las opciones de "
                               "lanzamiento, acéptalo y vuelve a pulsar.")
        _sleep(1)
    _sleep(8)   # que termine de cargar el menú
    return NetCon()


def _wait_demo_loaded(nc, timeout=150):
    """Tras «playdemo»: espera a que el mapa cargue (la consola vuelve a responder) y detecta errores."""
    i0 = nc.mark()
    t = time.time()
    _sleep(2)
    while time.time() - t < timeout:
        _check_cancel()
        bad = [ln for ln in nc.since(i0) if any(x in ln.lower() for x in
               ("couldn't open", "could not open", "failed to open", "unable to open", "bad demo", "invalid demo"))]
        if bad:
            raise RuntimeError("CS2 no pudo abrir la demo: " + bad[0])
        if nc.sync(timeout=5):
            _sleep(4)   # texturas y jugadores
            return
    raise RuntimeError("La demo tardó demasiado en cargar")


def _finalize(pieces, name):
    """Une las grabaciones de OBS (si hay varias), las pasa a MP4 sin recodificar y las deja en tu carpeta."""
    ff = clipenc.ffmpeg_path()
    folder = clipenc.clips_dir()
    folder.mkdir(parents=True, exist_ok=True)
    dest = clipenc.unique_path(folder, name + ".mp4")
    for p in pieces:   # OBS puede tardar un instante en soltar el archivo
        for _ in range(50):
            try:
                with open(p, "ab"):
                    break
            except OSError:
                time.sleep(0.2)
    if ff:
        lst = config.DATA_DIR / "clips" / f"concat-{uuid.uuid4().hex[:8]}.txt"
        lst.write_text("".join(f"file '{Path(p).as_posix()}'\n" for p in pieces), encoding="utf-8")
        args = [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                "-c", "copy", "-movflags", "+faststart", str(dest)]
        r = subprocess.run(args, capture_output=True, timeout=600, creationflags=NO_WINDOW)
        lst.unlink(missing_ok=True)
        if r.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            for p in pieces:
                Path(p).unlink(missing_ok=True)
            return dest
        _log("ffmpeg:", r.stderr.decode("utf-8", "replace")[-800:])
        dest.unlink(missing_ok=True)
    if len(pieces) == 1:   # sin ffmpeg: se mueve tal cual (puede ser .mkv)
        src = Path(pieces[0])
        dest = clipenc.unique_path(folder, name + src.suffix)
        shutil.move(str(src), str(dest))
        return dest
    raise RuntimeError("No se pudieron unir las grabaciones (falta ffmpeg)")


def _run(items, opts):
    obs = nc = None
    prev_scene = None
    pieces = []
    hud_set = False
    t_start = time.time()
    try:
        gsi.ignore_until(time.time() + 60)
        obs = _open_obs()
        if obs.call("GetRecordStatus").get("outputActive"):
            raise RuntimeError("OBS ya está grabando. Para esa grabación y vuelve a pulsar.")
        _check_cancel()
        nc = _open_cs2()
        _set(step="Preparando OBS…")
        if ensure_scene(obs):
            _log("escena creada")
        cur = obs.call("GetCurrentProgramScene")
        prev_scene = cur.get("currentProgramSceneName") or cur.get("sceneName")
        if prev_scene != SCENE:
            obs.call("SetCurrentProgramScene", {"sceneName": SCENE})
        loaded = None
        for i, it in enumerate(items):
            _set(i=i, pct=i / len(items))
            m = db.q1("SELECT demo_file, my_steamid, my_name FROM matches WHERE id=?", (it["match_id"],))
            if not m or not m["demo_file"] or not Path(m["demo_file"]).exists():
                raise RuntimeError(f"La demo de la partida {it['match_id']} ya no está en el disco")
            if loaded != m["demo_file"]:
                _set(step=f"Jugada {i + 1} de {len(items)}: abriendo la demo en CS2…")
                nc.send("demo_pause", f'playdemo "{Path(m["demo_file"])}"')
                _wait_demo_loaded(nc)
                loaded = m["demo_file"]
                if opts.get("hud") == "killfeed":
                    nc.send("cl_draw_only_deathnotices 1")
                    hud_set = True
            t0, t1 = int(it["t0"]), int(it["t1"])
            pre = int(opts.get("pre", 1) * TICKRATE)
            _set(step=f"Jugada {i + 1} de {len(items)}: buscando la ronda {it.get('round', '')}…")
            nc.send("demo_pause", f"demo_gototick {max(0, t0 - pre)}")
            nc.sync(15)
            _sleep(2.5)
            acc = int(m["my_steamid"]) - STEAM_OFFSET if m["my_steamid"] else None
            look = []
            if acc:
                look.append(f"spec_lock_to_accountid {acc}")
            if m["my_name"]:
                look.append(f'spec_player "{m["my_name"]}"')
            nc.send(*look)
            nc.sync(5)
            _sleep(0.8)
            _set(step=f"Jugada {i + 1} de {len(items)}: grabando…")
            obs.call("StartRecord")
            t = time.time()
            while not obs.call("GetRecordStatus").get("outputActive"):
                if time.time() - t > 10:
                    raise RuntimeError("OBS no empezó a grabar")
                _sleep(0.1)
            _sleep(0.3)
            nc.send("demo_resume")
            dur = (t1 - t0 + pre) / TICKRATE
            t = time.time()
            while time.time() - t < dur:
                _set(pct=(i + (time.time() - t) / dur) / len(items))
                _sleep(0.25)
            nc.send("demo_pause")
            r = obs.call("StopRecord")
            path = r.get("outputPath")
            if not path:
                raise RuntimeError("OBS no dijo dónde guardó la grabación")
            pieces.append(path)
            _log("pieza", path)
        _set(step="Guardando el vídeo en tu carpeta…", pct=0.99)
        dest = _finalize(pieces, _job["name"])
        pieces = []
        _set(state="done", step="¡Listo!", pct=1, name=dest.name, path=str(dest), size=dest.stat().st_size,
             seconds=round(time.time() - t_start))
    except _Cancelled:
        _set(state="cancelled", step="Grabación cancelada")
    except Exception as e:   # noqa: BLE001 — se muestra el motivo en la página
        _log("error", repr(e))
        _set(state="error", error=str(e), step="No se pudo grabar")
    finally:
        try:
            if obs:
                try:
                    if obs.call("GetRecordStatus").get("outputActive"):
                        r = obs.call("StopRecord")
                        if r.get("outputPath"):
                            pieces.append(r["outputPath"])
                except ObsError:
                    pass
                if prev_scene and prev_scene != SCENE:
                    try:
                        obs.call("SetCurrentProgramScene", {"sceneName": prev_scene})
                    except ObsError:
                        pass
                obs.close()
        except OSError:
            pass
        if nc:
            try:
                if hud_set:
                    nc.send("cl_draw_only_deathnotices 0")
                nc.send("demo_pause", "disconnect")
            except OSError:
                pass
            nc.close()
        if _job.get("state") != "done":
            for p in pieces:   # trozos a medias de una grabación fallida o cancelada
                try:
                    Path(p).unlink(missing_ok=True)
                except OSError:
                    pass
        gsi.ignore_until(time.time() + 15)


def start(items, name, opts=None):
    global _job
    with _job_lock:
        if _job and _job.get("state") == "running":
            raise RuntimeError("Ya se está grabando un clip 3D")
        if not items:
            raise RuntimeError("No hay jugadas")
        if in_match():
            raise RuntimeError("Estás en una partida: los clips 3D se graban con CS2 en el menú o cerrado")
        _job = {"id": uuid.uuid4().hex[:10], "state": "running", "step": "Empezando…", "i": 0, "n": len(items),
                "pct": 0, "error": None, "name": Path(clipenc.safe_name(name)).stem, "cancel": False}
        try:
            if LOG.is_file() and LOG.stat().st_size > 1_000_000:
                LOG.unlink()
        except OSError:
            pass
        _log("=== inicio", len(items), "jugadas", json.dumps(items))
        threading.Thread(target=_run, args=(items, opts or {}), daemon=True, name="clip3d").start()
        return status()


def cancel():
    if _job and _job.get("state") == "running":
        _job["cancel"] = True
    return status()
