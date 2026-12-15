"""Clips 3D: tus jugadas tal como se ven en el juego, grabadas con OBS.

Cómo funciona (y por qué es seguro para VAC):
- CS2 se abre por Steam en su modo oficial de herramientas (`-tools`, DLC gratuito «Workshop Tools»),
  que escucha a VConsole, la consola de Valve, en el puerto 29000. La app habla ese mismo protocolo
  para mandar los comandos que escribirías tú en la consola para ver una demo: `playdemo`,
  `demo_gototick`, `demo_pause`/`demo_resume` y `spec_player`. No se inyecta nada y no se toca la
  memoria ni los archivos del juego. (`-netconport` ya no existe en CS2: se comprobó el 3 dic 2026.)
- En modo herramientas CS2 no deja jugar partidas oficiales, así que al acabar la app lo cierra con el
  comando `quit` (salida normal del juego) si lo abrió ella. Si estás en una partida, no hace nada.
  Nunca cierra CS2 a la fuerza.
- OBS graba por su conexión para programas (obs-websocket, ya incluido en OBS 28 o superior).
  La contraseña se lee del archivo de configuración de OBS de este PC y no sale de él.
"""
import base64
import bz2
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import clipenc, config, db, gsi, procs

VCON_PORT = 29000              # VConsole: CS2 lo abre solo en modo herramientas (-tools)
TICKRATE = 64
OLD_SCENE = "CS2 FerniPlayer"
SCENE = "CS2 STATS"            # escena de OBS que la app crea (si no existe) con la captura de CS2
CS2_WINDOW = "Counter-Strike 2:SDL_app:cs2.exe"
NO_WINDOW = 0x08000000
LOG = config.DATA_DIR / "clips" / "clip3d.log"

_job = None
_job_lock = threading.Lock()
_launched_cs2 = False          # CS2 lo abrió esta app (en modo herramientas)
_launched_obs = None           # PID de OBS si lo abrió esta app (se cierra al acabar)
_launched_size = None          # tamaño pedido al abrirlo (Windows no deja la ventana mayor que el monitor)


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


# calidad elegida en la app → tamaño de la ventana de CS2 y del lienzo de OBS
RESOLUTIONS = {"720": (1280, 720), "1080": (1920, 1080), "2160": (3840, 2160)}
CAPTURE = "CS2 (ventana)"
AUDIO = "CS2 (sonido)"


def fit_capture(obs, cover=False):
    """Ajusta la captura de CS2 a todo el lienzo actual de OBS (tras cambiar su resolución).
    cover: la llena entera aunque sobre por los lados (vertical: CS2 sigue en 16:9 y se graba el centro,
    un recorte 9:16 para redes sociales)."""
    item_id = obs.call("GetSceneItemId", {"sceneName": SCENE, "sourceName": CAPTURE})["sceneItemId"]
    v = obs.call("GetVideoSettings")
    obs.call("SetSceneItemTransform", {"sceneName": SCENE, "sceneItemId": item_id, "sceneItemTransform": {
        "positionX": 0, "positionY": 0, "alignment": 5,
        "boundsType": "OBS_BOUNDS_SCALE_OUTER" if cover else "OBS_BOUNDS_SCALE_INNER",
        "boundsAlignment": 0, "boundsWidth": v["baseWidth"], "boundsHeight": v["baseHeight"]}})



TITLE_SRC = "CS2 STATS (título)"
LOWER_SRC = "CS2 STATS (texto)"


def _text_kind(obs):
    """Fuente de texto de Windows de esta versión de OBS (text_gdiplus, _v2, _v3…)."""
    try:
        kinds = obs.call("GetInputKindList", {"unversioned": False}).get("inputKinds", [])
    except ObsError:
        kinds = []
    tk = sorted(k for k in kinds if k.startswith("text_gdiplus"))
    return tk[-1] if tk else "text_gdiplus"


def texts_prepare(obs):
    """Textos de los clips (Configuración → Clips): un título grande al empezar cada jugada y una línea abajo con
    tu nombre, el mapa y la ronda. Son dos fuentes de texto de la escena de la app, ocultas salvo al grabar."""
    v = obs.call("GetVideoSettings")
    W, H = v["baseWidth"], v["baseHeight"]
    short = min(W, H)
    items = {it.get("sourceName"): it["sceneItemId"] for it in obs.call("GetSceneItemList", {"sceneName": SCENE}).get("sceneItems", [])}
    kind = _text_kind(obs)
    ids = {}
    for name, size, color in ((TITLE_SRC, round(short * .16), 0xFFFF5CB4), (LOWER_SRC, round(short * .042), 0xFFFFFFFF)):
        st = {"text": " ", "font": {"face": "Segoe UI", "size": size, "style": "Bold", "flags": 1},
              "color": color, "outline": True, "outline_size": max(3, size // 14), "outline_color": 0xFF000000}
        if name in items:
            ids[name] = items[name]
            obs.call("SetInputSettings", {"inputName": name, "inputSettings": st})
        else:
            r = obs.call("CreateInput", {"sceneName": SCENE, "inputName": name, "inputKind": kind, "inputSettings": st,
                                         "sceneItemEnabled": False}, ok_codes=(100, 601))
            ids[name] = r.get("sceneItemId") or obs.call("GetSceneItemId", {"sceneName": SCENE, "sourceName": name})["sceneItemId"]
        obs.call("SetSceneItemEnabled", {"sceneName": SCENE, "sceneItemId": ids[name], "sceneItemEnabled": False})
    # título: en el centro, algo por encima; línea: abajo a la izquierda (alineación OBS: 1 izq., 8 abajo, 0 centro)
    obs.call("SetSceneItemTransform", {"sceneName": SCENE, "sceneItemId": ids[TITLE_SRC], "sceneItemTransform": {
        "positionX": W / 2, "positionY": H * .38, "alignment": 0, "boundsType": "OBS_BOUNDS_NONE"}})
    obs.call("SetSceneItemTransform", {"sceneName": SCENE, "sceneItemId": ids[LOWER_SRC], "sceneItemTransform": {
        "positionX": round(short * .04), "positionY": H - round(short * .05), "alignment": 9, "boundsType": "OBS_BOUNDS_NONE"}})
    return ids


def texts_set(obs, ids, title=None, lower=None):
    """Pone (o quita, con None) cada texto."""
    for name, txt in ((TITLE_SRC, title), (LOWER_SRC, lower)):
        if name not in ids:
            continue
        if txt:
            obs.call("SetInputSettings", {"inputName": name, "inputSettings": {"text": txt}})
        obs.call("SetSceneItemEnabled", {"sceneName": SCENE, "sceneItemId": ids[name], "sceneItemEnabled": bool(txt)})


def _map_name(m):
    return (m or "?").split("_", 1)[-1].replace("dust2", "Dust II").title() if m else "?"


def ensure_scene(obs):
    """La escena «CS2 STATS» con la captura de la ventana de CS2 (tu escena normal no se toca).

    Captura de ventana con Windows Graphics Capture (method 2), no la captura de juego: esa inyecta un
    hook en CS2 y en modo herramientas tardaba en engancharse (salían ~25 s en negro, 3 dic 2026).
    La de Windows no toca CS2 y graba aunque la ventana no tenga el foco. Se ajusta al tamaño del vídeo."""
    created = False
    scenes = {s["sceneName"] for s in obs.call("GetSceneList").get("scenes", [])}
    if SCENE not in scenes and OLD_SCENE in scenes:   # la app se llamaba CS2 FerniPlayer
        obs.call("SetSceneName", {"sceneName": OLD_SCENE, "newSceneName": SCENE})
        scenes.add(SCENE)
    if SCENE not in scenes:
        obs.call("CreateScene", {"sceneName": SCENE})
        created = True
    items = obs.call("GetSceneItemList", {"sceneName": SCENE}).get("sceneItems", [])
    for it in items:   # la captura de juego de versiones anteriores de la app
        if it.get("sourceName") == "CS2 (juego)":
            obs.call("RemoveInput", {"inputName": "CS2 (juego)"}, ok_codes=(100, 600))
    item = next((it for it in items if it.get("sourceName") == CAPTURE), None)
    if item:
        item_id = item["sceneItemId"]
    else:
        r = obs.call("CreateInput", {"sceneName": SCENE, "inputName": CAPTURE, "inputKind": "window_capture",
                                     "inputSettings": {"window": CS2_WINDOW, "method": 2, "priority": 1,
                                                       "cursor": False, "client_area": True},
                                     "sceneItemEnabled": True}, ok_codes=(100, 601))
        item_id = r.get("sceneItemId") or obs.call("GetSceneItemId", {"sceneName": SCENE,
                                                                      "sourceName": CAPTURE})["sceneItemId"]
        created = True
    # el sonido de CS2: captura de audio de aplicación solo de cs2.exe (OBS 28+). Sin ella el clip solo
    # llevaba las fuentes de audio globales de OBS (3 dic 2026)
    if not any(it.get("sourceName") == AUDIO for it in items):
        obs.call("CreateInput", {"sceneName": SCENE, "inputName": AUDIO, "inputKind": "wasapi_process_output_capture",
                                 "inputSettings": {"window": CS2_WINDOW, "priority": 2},
                                 "sceneItemEnabled": True}, ok_codes=(100, 601))
        created = True
    fit_capture(obs)
    return created


# ================================================================ CS2 (VConsole, puerto 29000)
class VCon:
    """Cliente del protocolo de VConsole. Cada mensaje: tipo (4 letras), versión (2 bytes),
    longitud total (4 bytes, big-endian, cabecera incluida) y canal (2 bytes). CS2 manda lo que sale en
    su consola como mensajes PRNT (texto desde el byte 28 del contenido) y recibe comandos como CMND."""

    def __init__(self, port=VCON_PORT, timeout=3):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.s.settimeout(0.5)
        self.lines = []
        self.base = 0      # líneas ya descartadas (las marcas cuentan desde la conexión)
        self.lock = threading.Lock()
        self.alive = True
        threading.Thread(target=self._reader, daemon=True, name="cs2-vconsole").start()

    def _reader(self):
        buf = b""
        while self.alive:
            try:
                c = self.s.recv(1 << 20)
            except socket.timeout:
                continue
            except OSError:
                break
            if not c:
                break
            buf += c
            new = []
            while len(buf) >= 12:
                n = struct.unpack(">I", buf[6:10])[0]
                if n < 12:          # mensaje roto: se descarta lo recibido
                    buf = b""
                    break
                if len(buf) < n:
                    break
                typ, body, buf = buf[:4], buf[12:n], buf[n:]
                if typ == b"PRNT" and len(body) > 28:
                    for t in body[28:].split(b"\0")[0].decode("utf-8", "replace").splitlines():
                        if t.strip():
                            new.append(t.strip())
            if new:
                with self.lock:
                    self.lines.extend(new)
                    extra = len(self.lines) - 3000   # al conectar, CS2 manda todo su historial
                    if extra > 0:
                        del self.lines[:extra]
                        self.base += extra
        self.alive = False

    def send(self, *cmds):
        for c in cmds:
            _log("cs2>", c)
            p = c.encode("utf-8") + b"\0"
            self.s.sendall(b"CMND\x00\xd4" + struct.pack(">IH", len(p) + 12, 0) + p)

    def mark(self):
        with self.lock:
            return self.base + len(self.lines)

    def since(self, i):
        with self.lock:
            return self.lines[max(0, i - self.base):]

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
    """Sin conectarse: VConsole solo admite un cliente y una conexión de prueba cortaría la de la grabación."""
    try:
        return procs.tcp_listening(port)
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


# ================================================================ demos que ya no están en el disco
# Los Clips 2D salen de la repetición ya analizada (guardada en la base de datos); los 3D necesitan el .dem,
# que se borra con el tiempo. Su nombre (match730_<reserva>_<puerto>_<servidor>.dem) dice dónde lo guarda
# Valve, así que se vuelve a descargar (unas semanas después de la partida Valve lo borra). Se guardan aparte,
# fuera de las carpetas que escanea el importador, para que no se importen otra vez como partidas nuevas.
DEMO_CACHE = config.DATA_DIR / "demos3d"
DEMO_CACHE_MAX = 4
_VALVE_NAME = re.compile(r"match730_(\d{21})_(\d{10})_(\d+)\.dem$", re.I)


def valve_url(demo_file):
    m = _VALVE_NAME.match(Path(demo_file or "").name)
    return m and f"http://replay{m[3]}.valve.net/730/{m[1]}_{m[2]}.dem.bz2"


def demo_path(demo_file):
    """El .dem de la partida: donde se importó o, si ya no está, el descargado para los clips 3D."""
    if not demo_file:
        return None
    for p in (Path(demo_file), DEMO_CACHE / Path(demo_file).name):
        if p.is_file():
            return p
    return None


def _fetch_demo(demo_file, step):
    """Descarga de Valve la demo que ya no está en el disco (con el progreso en la página)."""
    url = valve_url(demo_file)
    if not url:
        raise RuntimeError(f"La demo {Path(demo_file).name} ya no está en el disco y no se puede volver a descargar")
    DEMO_CACHE.mkdir(parents=True, exist_ok=True)
    dest = DEMO_CACHE / Path(demo_file).name
    part = dest.with_suffix(".part")
    _log("descargando", url)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "cs2stats-local"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            dec = bz2.BZ2Decompressor()
            done = 0
            while True:
                _check_cancel()
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                done += len(chunk)
                out.write(dec.decompress(chunk))
                _set(step=f"{step} · {round(100 * done / total)}%" if total else step)
        part.replace(dest)
    except urllib.error.HTTPError as e:
        raise RuntimeError("Valve ya borró la demo de esa partida: no se puede grabar en 3D" if e.code == 404
                           else f"No se pudo descargar la demo de Valve (HTTP {e.code})") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"No se pudo descargar la demo de Valve: {e.reason}") from None
    finally:
        part.unlink(missing_ok=True)
    return dest


def _prune_demo_cache(keep):
    """Deja solo las demos descargadas más recientes (y siempre las de esta grabación)."""
    try:
        files = sorted(DEMO_CACHE.glob("*.dem"), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError:
        return
    for f in files[DEMO_CACHE_MAX:]:
        if f not in keep:
            try:
                f.unlink()
            except OSError:
                pass


def _ensure_demos(items):
    """Antes de abrir OBS y CS2: descarga las demos de las jugadas que ya no están en el disco."""
    ids = list(dict.fromkeys(it["match_id"] for it in items))
    rows = {r["id"]: r["demo_file"] for r in db.q(
        f"SELECT id, demo_file FROM matches WHERE id IN ({','.join('?' * len(ids))})", ids)}
    paths = {}
    missing = [i for i in ids if not demo_path(rows.get(i))]
    for n, i in enumerate(missing):
        if not rows.get(i):
            raise RuntimeError(f"La partida {i} no tiene demo: no se puede grabar en 3D")
        step = f"Descargando la demo {n + 1} de {len(missing)} de Valve" if len(missing) > 1 else "Descargando la demo de Valve"
        _fetch_demo(rows[i], step)
    for i in ids:
        paths[i] = demo_path(rows.get(i))
        if paths[i] and paths[i].parent == DEMO_CACHE:
            os.utime(paths[i])   # recién usada: la última en borrarse
    _prune_demo_cache(set(paths.values()))
    return paths


def check():
    """Estado de lo necesario para grabar (para la página)."""
    od = obs_dir()
    cfg = obs_ws_config()
    names = procs.process_names()
    obs_running = "obs64.exe" in names
    out = {"obs": {"installed": bool(od), "running": obs_running, "ws_enabled": bool(cfg and cfg["enabled"]),
                   "port": cfg["port"] if cfg else 4455, "ok": False, "error": None, "version": None,
                   "busy": False},
                      "cs2": {"installed": bool(cs2_exe()), "running": "cs2.exe" in names,
                   "console": "cs2.exe" in names and _port_open(VCON_PORT), "in_match": in_match()},
           "steam": "steam.exe" in names,
           "ffmpeg": bool(clipenc.ffmpeg_path()),
           "job": status()}
    # Partidas con la demo en el disco, y las que ya no la tienen (la app solo guarda las 10 últimas y CS2
    # vacía su carpeta replays) pero Valve aún la sirve: esas se descargan al grabar
    out["demos"], out["valve"] = [], []
    for r in db.q("SELECT id, demo_file FROM matches WHERE demo_file IS NOT NULL"):
        if demo_path(r["demo_file"]):
            out["demos"].append(r["id"])
        elif valve_url(r["demo_file"]):
            out["valve"].append(r["id"])
    if obs_running and out["obs"]["ws_enabled"] and not procs.tcp_listening(out["obs"]["port"]):
        out["obs"]["error"] = ("sin ventana ni WebSocket, seguramente colgado al cerrarlo: ciérralo en el "
                               "Administrador de tareas (obs64.exe) y la app lo abrirá sola")
    elif obs_running and out["obs"]["ws_enabled"]:
        try:
            o = obs_connect(timeout=2)
            try:
                v = o.call("GetVersion")
                out["obs"]["version"] = v.get("obsVersion")
                out["obs"]["ok"] = True
            finally:
                o.close()
        except (OSError, ObsError) as e:
            # «not ready»: OBS se está abriendo o cerrando (p. ej. la app lo cierra justo al acabar un clip):
            # no es un fallo, la página vuelve a mirar en unos segundos
            if "not ready" in str(e).lower():
                out["obs"]["busy"] = True
            else:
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
    global _launched_obs
    od = obs_dir()
    if not od:
        raise RuntimeError("OBS Studio no está instalado")
    cfg = obs_ws_config()
    if not cfg or not cfg["enabled"]:
        raise RuntimeError("Activa en OBS: Herramientas → Configuración del servidor WebSocket → «Habilitar servidor WebSocket»")
    if "obs64.exe" not in procs.process_names():
        _set(step="Abriendo OBS…")
        bindir = od / "bin" / "64bit"
        # minimizado en la bandeja y sin el aviso de «OBS no se cerró bien» que bloquearía el arranque
        args = [str(bindir / "obs64.exe"), "--minimize-to-tray", "--disable-shutdown-check",
                "--disable-missing-files-check", "--disable-updater"]
        # fuera del «job» de Windows del servidor: si el servidor se cierra de golpe, OBS no muere con él
        # (eso deja a OBS pidiendo el modo seguro al abrirlo la próxima vez, visto el 3 dic 2026)
        try:
            pr = subprocess.Popen(args, cwd=str(bindir),
                                  creationflags=0x00000008 | 0x00000200 | 0x01000000)   # DETACHED + NEW_GROUP + BREAKAWAY
        except OSError:
            pr = subprocess.Popen(args, cwd=str(bindir), creationflags=0x00000008 | 0x00000200)
        _launched_obs = pr.pid
        _log("OBS abierto por la app, PID", pr.pid)
    else:
        # OBS a veces se queda colgado al cerrarlo: el proceso sigue vivo, pero sin ventana ni WebSocket
        # (visto el 3 dic 2026). Si no lo abrió la app y no escucha, no se toca: se avisa
        t = time.time()
        while not procs.tcp_listening(cfg["port"]):
            if "obs64.exe" not in procs.process_names():
                return _open_obs()   # se acabó de cerrar: se abre de nuevo
            if time.time() - t > 15:
                raise RuntimeError("OBS está abierto pero no responde (seguramente se quedó colgado al cerrarlo). "
                                   "Ciérralo en el Administrador de tareas (obs64.exe) y vuelve a pulsar: "
                                   "la app lo abrirá sola.")
            _sleep(1)
    t = time.time()
    while True:
        try:
            o = obs_connect(timeout=3)
            # recién abierto, OBS acepta la conexión pero responde «not ready» unos segundos (3 dic 2026)
            while True:
                try:
                    o.call("GetRecordStatus")
                    return o
                except ObsError as e:
                    if "not ready" not in str(e).lower() or time.time() - t > 60:
                        o.close()
                        raise
                    _sleep(1)
        except (OSError, ObsError) as e:
            if isinstance(e, ObsError) and "contraseña" in str(e):
                raise RuntimeError(str(e))
            if time.time() - t > 40:
                raise RuntimeError("OBS no responde por WebSocket: " + str(e))
            _sleep(1)


def _obs_main_window(pid):
    """Ventana principal de OBS («OBS 33.0.1 - Perfil: …») del proceso pid, aunque esté oculta en la bandeja."""
    import ctypes
    from ctypes import wintypes as W
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _l):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            t = ctypes.create_unicode_buffer(256)
            c = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(h, t, 256)
            u.GetClassNameW(h, c, 256)
            if t.value.startswith("OBS ") and "QWindowIcon" in c.value:
                found.append(h)
        return True

    u.EnumWindows(cb, 0)
    return found[0] if found else None


def _obs_dialogs(pid, main):
    """Avisos visibles de OBS (ventanas propias del proceso que no son la principal)."""
    import ctypes
    from ctypes import wintypes as W
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _l):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and h != main and u.IsWindowVisible(h):
            c = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(h, c, 256)
            if "QWindowIcon" in c.value:
                found.append(h)
        return True

    u.EnumWindows(cb, 0)
    return found


def _close_obs(timeout=20):
    """Cierra con normalidad el OBS que abrió la app: WM_CLOSE a su ventana principal, como la X (OBS guarda
    su configuración). taskkill sin /F no basta con OBS minimizado en la bandeja (probado el 3 dic 2026).
    Si el usuario lo abrió él, no se toca."""
    import ctypes
    global _launched_obs
    pid, _launched_obs = _launched_obs, None
    h = _obs_main_window(pid)
    if not h:
        _log("no encuentro la ventana de OBS: se deja abierto")
        return
    # un aviso de OBS abierto (p. ej. «Errores de extensión» al arrancar) bloquea el cierre: se cierra
    # antes, como pulsar «Descartar» (visto el 3 dic 2026)
    for d in _obs_dialogs(pid, h):
        ctypes.windll.user32.PostMessageW(d, 0x0010, 0, 0)
        time.sleep(0.5)
    ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)   # WM_CLOSE
    t = time.time()
    while time.time() - t < timeout and "obs64.exe" in procs.process_names():
        time.sleep(0.5)
    _log("OBS cerrado" if "obs64.exe" not in procs.process_names() else "OBS no se cerró (se deja abierto)")


def _launch_cs2(sp, size, tries=3, wait=25):
    """Pide a Steam que abra CS2 en modo herramientas y espera a que aparezca el proceso.

    La descarga automática de demos usa un ayudante que ante Steam cuenta como CS2 (AppID 730): si
    coincide con la petición, Steam la rechaza («AppError_16», visto el 3 dic 2026). Por eso se toma su
    candado mientras se abre (con CS2 en marcha ya no lo lanza) y, si aun así falla, se reintenta."""
    from . import autodemo
    got = autodemo._lock.acquire(timeout=100)   # su ayudante tarda como mucho 90 s
    try:
        for n in range(tries):
            # -noassetbrowser: opción oficial para que no se abra el Asset Browser de las herramientas.
            # -w/-h: tamaño de la ventana del juego (CS2 la crea a ese tamaño exacto; comprobado)
            subprocess.Popen([str(sp / "steam.exe"), "-applaunch", "730", "-tools", "-noassetbrowser", "-novid",
                              "-w", str(size[0]), "-h", str(size[1])],
                             creationflags=0x00000008 | 0x00000200)
            t = time.time()
            while time.time() - t < wait:
                if procs.is_running("cs2.exe"):
                    return
                _sleep(1)
            _log("Steam no abrió CS2, intento", n + 1)
        raise RuntimeError("Steam no abrió CS2. Si mostró un aviso, acéptalo y vuelve a pulsar.")
    finally:
        if got:
            autodemo._lock.release()


def cs2_window_size():
    """Tamaño (sin bordes) de la ventana del juego de CS2, o None. Solo lee datos de la ventana."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    h = u.FindWindowW("SDL_app", "Counter-Strike 2")
    if not h:
        return None
    r = wintypes.RECT()
    u.GetClientRect(h, ctypes.byref(r))
    return (r.right, r.bottom)


def _quit_cs2(nc, timeout=20):
    """Sale de CS2 con «quit». La conexión debe seguir abierta hasta que CS2 lo procese."""
    nc.send("quit")
    t = time.time()
    while nc.alive and time.time() - t < timeout:
        time.sleep(0.2)
    nc.close()
    t = time.time()
    while procs.is_running("cs2.exe") and time.time() - t < 60:
        time.sleep(1)   # sin _sleep: esto también se usa al cancelar


def _connect_when_ready(timeout=150):
    """Espera a que CS2 conteste por VConsole con UNA conexión que se mantiene abierta.

    Mientras el juego carga, el puerto ya está abierto pero CS2 tarda en contestar. Abrir y cerrar la
    conexión una y otra vez en ese rato tumbó CS2 con «FATAL ERROR: Cannot recover from failed socket
    shutdown» (3 dic 2026); por eso solo se reconecta si es CS2 quien la cierra."""
    t = time.time()
    nc = None
    while time.time() - t < timeout:
        _check_cancel()
        if not procs.is_running("cs2.exe"):
            raise RuntimeError("CS2 se cerró mientras cargaba")
        if nc is None or not nc.alive:
            if nc is not None:
                _sleep(3)   # CS2 cortó: se le da un respiro antes de volver a conectar
            try:
                nc = VCon()
            except OSError:
                nc = None
                _sleep(2)
                continue
        try:
            if nc.sync(5):
                _log("CS2 responde por VConsole tras", round(time.time() - t), "s")
                return nc
        except RuntimeError:   # CS2 cerró la conexión
            pass
    raise RuntimeError("CS2 abrió VConsole pero no responde (¿tiene un aviso abierto?)")


def _open_cs2(size):
    """Conecta con VConsole de CS2; si CS2 está cerrado, lo abre por Steam en modo herramientas con la
    ventana del juego al tamaño de la calidad elegida."""
    global _launched_cs2, _launched_size
    if _port_open(VCON_PORT):
        nc = _connect_when_ready(30)
        cur = cs2_window_size()
        if not _launched_cs2 or _launched_size == size:
            if cur != size and not _launched_cs2:
                _log("CS2 ya estaba abierto a", cur, "y no lo abrió la app: se graba a ese tamaño")
            return nc
        # lo abrió la app a otro tamaño: se cierra con normalidad y se vuelve a abrir
        _set(step=f"Reabriendo CS2 a {size[0]}×{size[1]}…")
        _quit_cs2(nc)
        _launched_cs2 = False
    if procs.is_running("cs2.exe"):
        raise RuntimeError("CS2 ya está abierto en modo normal. Ciérralo tú y vuelve a pulsar: "
                           "la app lo abrirá en modo herramientas (no lo cierro yo).")
    sp = config.steam_path()
    if not sp or not (sp / "steam.exe").is_file():
        raise RuntimeError("No encuentro Steam")
    _set(step="Abriendo CS2 en modo herramientas (tarda un poco)…")
    _launch_cs2(sp, size)
    _launched_cs2, _launched_size = True, size
    t = time.time()
    while not _port_open(VCON_PORT):
        if not procs.is_running("cs2.exe"):
            raise RuntimeError("CS2 se cerró al abrirse en modo herramientas")
        if time.time() - t > 150:
            raise RuntimeError("CS2 no abrió VConsole. ¿Está instalado el DLC gratuito «Counter-Strike 2 "
                               "Workshop Tools»? (Steam → CS2 → Propiedades → DLC). Si CS2 muestra un aviso "
                               "de archivos que faltan, es eso.")
        _sleep(1)
    nc = _connect_when_ready()
    _sleep(3)
    cur = cs2_window_size()
    if cur != size:   # p. ej. 4K en un monitor de 1080p: OBS lo amplía al tamaño del vídeo
        _log("ventana de CS2 a", cur, "en vez de", size, "(no cabe en el monitor)")
    return nc


def _cvar(nc, name):
    """Valor actual de un ajuste de la consola de CS2 (o None si no responde)."""
    i = nc.mark()
    nc.send(name)
    nc.sync(5)
    for ln in nc.since(i):
        if ln.startswith(name + " = "):
            return ln.split(" = ", 1)[1].split()[0]
    return None


_DEMO_ERRORS = ("couldn't open", "could not open", "failed to open", "unable to open", "bad demo",
                "invalid demo", "fatal error")


def _demo_error(lines):
    """Solo cuenta si habla de la demo o es un error fatal (CS2 escribe otros «couldn't open» sin
    importancia, como el de ServerConfig.vdf al cerrar el mapa del modo herramientas)."""
    def bad_line(ln):
        lo = ln.lower()
        return "fatal error" in lo or (any(x in lo for x in _DEMO_ERRORS) and ("demo" in lo or ".dem" in lo))
    bad = [ln for ln in lines if bad_line(ln)]
    return bad[0] if bad else None


def _wait_demo_loaded(nc, i0, timeout=150):
    """Tras «playdemo»: espera a «Host activate: Playing Demo», que CS2 escribe solo cuando la demo ha
    terminado de cargar, y unos segundos más. Saltar de tick durante la carga tumba CS2 con
    «FATAL ERROR: CopyNewEntity» (comprobado el 3 dic 2026); con la demo cargada el salto va bien.
    No sirve «GAME_UI_STATE_INGAME»: puede quedar de una demo anterior y llegar antes de tiempo."""
    t = time.time()
    while time.time() - t < timeout:
        _check_cancel()
        if not nc.alive:
            raise RuntimeError("Se cerró la conexión con CS2")
        lines = nc.since(i0)
        bad = _demo_error(lines)
        if bad:
            raise RuntimeError("CS2 no pudo abrir la demo: " + bad)
        if any(ln.startswith("Host activate: Playing Demo") for ln in lines):
            _log("demo cargada tras", round(time.time() - t, 1), "s")
            nc.send("demo_pause")
            nc.sync(15)
            _sleep(8)   # texturas, jugadores y el primer paquete completo
            bad = _demo_error(nc.since(i0))
            if bad or not nc.alive:
                raise RuntimeError("CS2 falló al cargar la demo: " + (bad or "se cerró"))
            return
        _sleep(0.3)
    raise RuntimeError("La demo tardó demasiado en cargar")


class _KeepPieces(RuntimeError):
    """Error tras el que hay que conservar las grabaciones de OBS."""


def _wait_obs_file(obs, path, timeout=60):
    """Tras «StopRecord»: espera a que OBS cierre la grabación (escribe el índice del MP4 al final, y con
    grabaciones grandes tarda: con 250 MB ffmpeg leyó el archivo a medias el 3 dic 2026) y a que el
    archivo deje de crecer."""
    t = time.time()
    while obs.call("GetRecordStatus").get("outputActive"):
        if time.time() - t > timeout:
            raise RuntimeError("OBS no terminó de guardar la grabación")
        time.sleep(0.2)
    last, stable = -1, 0
    while stable < 3:   # mismo tamaño durante 3 lecturas seguidas (~0,75 s)
        if time.time() - t > timeout:
            raise RuntimeError("OBS no terminó de guardar la grabación")
        try:
            size = os.path.getsize(path)
        except OSError:
            size = -1
        stable = stable + 1 if size == last and size > 0 else 0
        last = size
        time.sleep(0.25)


def _finalize(pieces, name, chosen=None):
    """Une las grabaciones de OBS (si hay varias), las pasa a MP4 sin recodificar y las deja en tu carpeta de
    clips 3D (o donde elegiste en «Guardar como»)."""
    from . import saves
    ff = clipenc.ffmpeg_path()
    folder = saves.folder("clips3d")
    folder.mkdir(parents=True, exist_ok=True)
    dest = Path(chosen).with_suffix(".mp4") if chosen else clipenc.unique_path(folder, name + ".mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if ff:
        lst = config.DATA_DIR / "clips" / f"concat-{uuid.uuid4().hex[:8]}.txt"
        lst.write_text("".join(f"file '{Path(p).as_posix()}'\n" for p in pieces), encoding="utf-8")
        args = [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                # vídeo tal cual; el audio se normaliza a -16 LUFS (estándar para vídeos): el sonido de CS2
                # llegaba muy bajo (-55 dB de media) con el volumen del juego del usuario (3 dic 2026)
                "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)]
        r = subprocess.run(args, capture_output=True, timeout=600, creationflags=NO_WINDOW)
        lst.unlink(missing_ok=True)
        if r.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            for p in pieces:
                Path(p).unlink(missing_ok=True)
            return dest
        _log("ffmpeg:", r.stderr.decode("utf-8", "replace")[-800:])
        dest.unlink(missing_ok=True)
        # no se mueve ni se borra la grabación de OBS: puede ser lo único que quede de la jugada
        raise _KeepPieces("No se pudo pasar a MP4. La grabación de OBS sigue en " + str(Path(pieces[0]).parent))
    if len(pieces) == 1:   # sin ffmpeg: se mueve tal cual (puede ser .mkv)
        src = Path(pieces[0])
        dest = Path(chosen).with_suffix(src.suffix) if chosen else clipenc.unique_path(folder, name + src.suffix)
        shutil.move(str(src), str(dest))
        return dest
    raise RuntimeError("No se pudieron unir las grabaciones (falta ffmpeg)")


def _obs_prepare(obs, size, fps=60):
    """Ajustes temporales de OBS para el clip (se deshacen en _obs_restore):
    - el lienzo y la salida de vídeo al tamaño de la calidad elegida y los FPS elegidos (30 o 60)
      (si OBS no está emitiendo ni grabando);
    - micrófonos y audio del escritorio silenciados: el clip lleva solo el sonido de CS2 (su propia
      captura de audio de aplicación en la escena de la app). Tus fuentes no se borran ni se cambian."""
    st = {"video": None, "muted": []}
    v = obs.call("GetVideoSettings")
    keys = ("baseWidth", "baseHeight", "outputWidth", "outputHeight", "fpsNumerator", "fpsDenominator")
    want = (*size, *size, fps, 1)
    if tuple(v.get(k) for k in keys) != want:
        try:
            obs.call("SetVideoSettings", dict(zip(keys, want)))
            st["video"] = {k: v[k] for k in keys}
            _log("OBS a", size, f"{fps} fps", "antes", st["video"])
        except ObsError as e:   # p. ej. si estás emitiendo: se graba al tamaño que tenga OBS
            _log("no se pudo cambiar la resolución de OBS:", e)
    for name in (obs.call("GetSpecialInputs") or {}).values():
        if name and not obs.call("GetInputMute", {"inputName": name}).get("inputMuted"):
            obs.call("SetInputMute", {"inputName": name, "inputMuted": True})
            st["muted"].append(name)
    if st["muted"]:
        _log("silenciado en OBS mientras graba:", st["muted"])
    return st


def _obs_restore(obs, st):
    for name in st.get("muted") or []:
        try:
            obs.call("SetInputMute", {"inputName": name, "inputMuted": False})
        except ObsError as e:
            _log("no se pudo reactivar", name, e)
    if st.get("video"):
        t = time.time()   # OBS solo cambia la resolución sin salidas activas
        while obs.call("GetRecordStatus").get("outputActive") and time.time() - t < 60:
            time.sleep(0.2)
        try:
            obs.call("SetVideoSettings", st["video"])
        except ObsError as e:
            _log("no se pudo devolver la resolución de OBS:", e)


def _run(items, opts):
    global _launched_cs2
    obs = nc = None
    prev_scene = None
    pieces = []
    hud_set = False
    restore = {}       # ajustes de CS2 cambiados para grabar → su valor anterior
    obs_state = None   # ajustes de OBS cambiados para grabar
    texts = None       # fuentes de texto de OBS (título y línea de abajo)
    size = RESOLUTIONS.get(str(opts.get("q")), RESOLUTIONS["1080"])
    vertical = opts.get("fmt") == "9:16"
    window = size   # CS2 siempre en 16:9 (1920×1080…), como se juega
    if vertical:    # el vídeo, de pie (1080×1920…): OBS recorta el centro de la imagen de CS2
        size = (size[1], size[0])
        # la franja central es solo un 32 % del ancho: CS2 se abre lo más grande posible (pide 4K y Windows
        # lo deja al tamaño del monitor) para que el recorte salga nítido también a 1080p o 720p
        window = RESOLUTIONS["2160"]
    fps = 30 if str(opts.get("fps")) == "30" else 60
    t_start = time.time()
    try:
        demos = _ensure_demos(items)   # antes de abrir nada: una descarga puede tardar un par de minutos
        try:
            from . import clipextras
            xray = clipextras.settings()["rayos_x"]
        except Exception:   # noqa: BLE001 — sin ajustes legibles, como viene por defecto: sin rayos X
            xray = False
        _check_cancel()
        gsi.ignore_until(time.time() + 60)
        obs = _open_obs()
        if obs.call("GetRecordStatus").get("outputActive"):
            raise RuntimeError("OBS ya está grabando. Para esa grabación y vuelve a pulsar.")
        _check_cancel()
        nc = _open_cs2(window)
        _set(step="Preparando OBS…")
        if ensure_scene(obs):
            _log("escena creada")
        obs_state = _obs_prepare(obs, size, fps)
        fit_capture(obs, cover=vertical)
        try:   # textos encima del vídeo (Configuración → Clips); si se desactivan, se quedan ocultos
            from . import clipextras
            texts = texts_prepare(obs)
            if not clipextras.settings()["textos"]:
                texts = None
        except ObsError as e:
            _log("no se pudieron preparar los textos:", e)
            texts = None
        cur = obs.call("GetCurrentProgramScene")
        prev_scene = cur.get("currentProgramSceneName") or cur.get("sceneName")
        if prev_scene != SCENE:
            obs.call("SetCurrentProgramScene", {"sceneName": SCENE})
        loaded = None
        for i, it in enumerate(items):
            _set(i=i, pct=i / len(items))
            m = db.q1("SELECT demo_file, my_steamid, my_name, map FROM matches WHERE id=?", (it["match_id"],))
            demo = demos.get(it["match_id"])
            if not m or not demo or not demo.is_file():
                raise RuntimeError(f"La demo de la partida {it['match_id']} ya no está en el disco")
            if loaded != demo:
                # antes de playdemo: CS2 lee demo_ui_mode al empezar la demo (puesto después, la barra de
                # control salía en el vídeo con el ratón encima de la ventana, 3 dic 2026). Además, que
                # CS2 dibuje y suene aunque su ventana no tenga el foco (si no, la captura podía quedarse
                # congelada ~25 s y el clip salía mudo)
                # Fotogramas: los clips salían con ~40 imágenes distintas por segundo en un vídeo de 60
                # (medido con mpdecimate el 5 dic 2026: alterna 1 y 2 fotogramas repetidos). Mientras graba,
                # CS2 dibuja al doble de los fps elegidos y sin la pausa que mete cuando no tiene el foco.
                # Estos tres solo se tocan si CS2 los reconoce (default None: si no responde, no se cambian)
                for cv, val, default in (("demo_ui_mode", "0", "2"), ("r_always_render_all_windows", "1", "false"),
                                        ("snd_mute_losefocus", "0", "true"),
                                        # rayos X (Configuración → Clips; por defecto, quitados): al ver una
                                        # demo, CS2 dibuja la silueta de los jugadores a través de las paredes
                                        ("spec_show_xray", "1" if xray else "0", "1"),
                                        ("fps_max", str(fps * 2), None), ("fps_max_tools", str(fps * 2), None),
                                        ("engine_no_focus_sleep", "0", None)):
                    if cv not in restore:
                        before = _cvar(nc, cv) or default
                        if before is None:
                            _log("CS2 no tiene", cv)
                            continue
                        if cv in ("fps_max", "fps_max_tools") and before not in ("0", "0.0"):
                            # Al acabar se deja sin límite (fps_max 0): si se devolvía lo leído, un límite que
                            # había quedado de una grabación anterior (120) se quedaba para siempre (9 dic 2026)
                            _log(f"{cv} estaba en {before}: al acabar se deja en 0")
                            before = "0"
                        restore[cv] = before
                        nc.send(f"{cv} {val}")
                _set(step=f"Jugada {i + 1} de {len(items)}: abriendo la demo en CS2…")
                i0 = nc.mark()
                nc.send(f'playdemo "{demo}"')
                _wait_demo_loaded(nc, i0)
                loaded = demo
                if opts.get("hud") == "killfeed":
                    nc.send("cl_draw_only_deathnotices 1")
                    hud_set = True
            # Tramos de la jugada: entera, o solo lo importante (cada baja con unos segundos antes y después;
            # los ratos sin nada entre medias se saltan y las grabaciones se unen al final)
            parts = [(int(a), int(b)) for a, b in (it.get("cuts") or [])] or [(int(it["t0"]), int(it["t1"]))]
            # 1 s antes del primer tramo, para que CS2 ya esté en marcha; los demás ya empiezan antes de la baja
            pres = [int(opts.get("pre", 1) * TICKRATE)] + [0] * (len(parts) - 1)
            total = sum(b - a + pr for (a, b), pr in zip(parts, pres)) / TICKRATE or 1
            done = 0.0
            for j, ((t0, t1), pre) in enumerate(zip(parts, pres)):
                tag = f"Jugada {i + 1} de {len(items)}" + (f" (tramo {j + 1} de {len(parts)})" if len(parts) > 1 else "")
                _set(step=f"{tag}: buscando la ronda {it.get('round', '')}…" if j == 0 else f"{tag}: saltando al momento siguiente…")
                i0 = nc.mark()
                nc.send("demo_pause", f"demo_gototick {max(0, t0 - pre)}")
                nc.sync(15)
                _sleep(2.5 if j == 0 else 1.5)
                bad = _demo_error(nc.since(i0))
                if bad or not nc.alive:
                    raise RuntimeError("CS2 falló al saltar a la jugada: " + (bad or "se cerró"))
                pov = str(it.get("pov") or m["my_name"] or "").replace('"', "")   # tú u otro jugador (Buscador de jugadas)
                if pov:   # spec_lock_to_accountid ya no existe en CS2: se sigue por nombre
                    nc.send(f'spec_player "{pov}"')
                nc.sync(5)
                _sleep(0.8)
                _set(step=f"{tag}: grabando…")
                title_on = texts is not None and bool(it.get("title")) and j == 0   # el título, solo al empezar
                if texts is not None:
                    try:
                        lower = " · ".join(x for x in (pov or m["my_name"], _map_name(m["map"]), f"Ronda {it.get('round')}" if it.get("round") else "",
                                                       it.get("sub")) if x)
                        texts_set(obs, texts, title=(it.get("title") or None) if title_on else None, lower=lower)
                    except ObsError as e:
                        _log("textos:", e)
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
                    _set(pct=(i + (done + time.time() - t) / total) / len(items))
                    if title_on and time.time() - t > 2.5:   # el título grande, solo al empezar la jugada
                        title_on = False
                        try:
                            texts_set(obs, {TITLE_SRC: texts[TITLE_SRC]}, title=None)
                        except ObsError:
                            pass
                    _sleep(0.25)
                nc.send("demo_pause")
                done += dur
                r = obs.call("StopRecord")
                path = r.get("outputPath")
                if not path:
                    raise RuntimeError("OBS no dijo dónde guardó la grabación")
                pieces.append(path)
                _wait_obs_file(obs, path)
                _log("pieza", path, os.path.getsize(path))
        _set(step="Guardando el vídeo en tu carpeta…", pct=0.99)
        dest = _finalize(pieces, _job["name"], opts.get("dest"))
        try:   # música de fondo (Configuración → Clips), si la elegiste
            from . import clipextras
            if clipextras.settings()["musica_on"]:
                _set(step="Añadiendo la música…")
                clipextras.add_music(dest)
        except Exception as e:   # noqa: BLE001 — el clip ya está guardado
            _log("música:", e)
        if opts.get("dest"):
            from . import saves
            saves.remember(dest)
        pieces = []
        _set(state="done", step="¡Listo!", pct=1, name=dest.name, path=str(dest), size=dest.stat().st_size,
             seconds=round(time.time() - t_start))
    except _KeepPieces as e:
        pieces = []
        _log("error", repr(e))
        _set(state="error", error=str(e), step="No se pudo guardar")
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
                if texts:
                    try:
                        texts_set(obs, texts)   # los textos, ocultos otra vez
                    except ObsError:
                        pass
                if obs_state:
                    _obs_restore(obs, obs_state)
                if prev_scene and prev_scene != SCENE:
                    try:
                        obs.call("SetCurrentProgramScene", {"sceneName": prev_scene})
                    except ObsError:
                        pass
                obs.close()
        except OSError:
            pass
        if _launched_obs:
            _close_obs()
        if nc:
            try:
                if hud_set:
                    nc.send("cl_draw_only_deathnotices 0")
                for cv, val in restore.items():
                    nc.send(f"{cv} {val}")
                i_menu = nc.mark()
                nc.send("demo_pause", "disconnect")
                nc.sync(10)   # que CS2 aplique lo anterior antes de cerrar la conexión
                if _launched_cs2:
                    # «quit» justo al salir de la demo dejó CS2 colgado al cerrarse (3 dic 2026): antes se
                    # espera a que vuelva al menú principal y a que termine de cargarlo
                    t = time.time()
                    while time.time() - t < 30 and nc.alive and not any(
                            "-> CSGO_GAME_UI_STATE_MAINMENU" in ln for ln in nc.since(i_menu)):
                        time.sleep(0.3)
                    time.sleep(5)
                    nc.sync(10)
                # en modo herramientas no se puede jugar: si lo abrió la app, sale del juego con normalidad.
                # La conexión tiene que seguir abierta hasta que CS2 lo procese (si se cierra justo
                # después de enviarlo, CS2 descarta el comando: comprobado el 3 dic 2026)
                if _launched_cs2:
                    _quit_cs2(nc)
                    _launched_cs2 = False
            except (OSError, RuntimeError):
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
