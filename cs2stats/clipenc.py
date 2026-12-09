"""Clips con la tarjeta gráfica (NVENC) a través de ffmpeg.

La página dibuja cada fotograma del clip (como siempre) y manda sus píxeles RGBA aquí. Aquí se pasan tal cual a
ffmpeg, que los convierte a YUV con la matriz BT.709 y los codifica con NVENC (H.264, H.265 o AV1) a calidad
constante. Funciona igual desde Chrome que desde la app de escritorio, y no depende de que el navegador deje
usar la tarjeta (WebCodecs queda de reserva en la página).

Color 4:4:4: guarda el color a resolución completa (sin la pérdida de 4:2:0 en trazos finos de color). Se ve en VLC
y en PC; para móviles o redes sociales es mejor 4:2:0.
"""
import base64
import glob
import hashlib
import os
import queue
import shutil
import socket
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse


from . import db
from .config import DATA_DIR, ROOT

LOG_DIR = DATA_DIR / "clips"   # registros de ffmpeg (los vídeos van a la carpeta que elijas)
DIR_FILE = DATA_DIR / "clips_dir.txt"   # la carpeta elegida, también para el codificador en Rust de la app
NO_WINDOW = 0x08000000
FPS = 60
MAX_AGE = 24 * 3600            # los registros de ffmpeg se borran al día
CODECS = {"h264": "h264_nvenc", "hevc": "hevc_nvenc", "av1": "av1_nvenc"}
HAS_444 = {"h264", "hevc"}     # AV1 por NVENC (RTX 40) solo hace 4:2:0

_ffmpeg = None
_caps = None
_caps_lock = threading.Lock()
_jobs = {}
_jobs_lock = threading.Lock()


def ffmpeg_path():
    """ffmpeg del PATH; si no, el de winget; si no, uno junto a la app (tools/ffmpeg)."""
    global _ffmpeg
    if _ffmpeg and Path(_ffmpeg).is_file():
        return _ffmpeg
    cands = [shutil.which("ffmpeg")]
    la = os.environ.get("LOCALAPPDATA")
    if la:
        cands += sorted(glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "bin", "ffmpeg.exe"),
                                  recursive=True), reverse=True)
    cands.append(str(ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"))   # el que lleva la versión instalada
    _ffmpeg = next((c for c in cands if c and Path(c).is_file()), None)
    return _ffmpeg


def _try_encode(ff, codec, chroma):
    """Codifica de verdad 2 fotogramas pequeños: así se sabe si la tarjeta y el controlador lo admiten."""
    args = [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:r=60:d=0.034",
            "-vf", f"format={chroma}", "-c:v", CODECS[codec]]
    if codec == "h264" and chroma == "yuv444p":
        args += ["-profile:v", "high444p"]
    args += ["-f", "null", "-"]
    try:
        return subprocess.run(args, capture_output=True, timeout=20, creationflags=NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def caps(refresh=False):
    """Qué codificadores NVENC funcionan en este PC (se comprueba una vez)."""
    global _caps
    with _caps_lock:
        if _caps is not None and not refresh:
            return _caps
        ff = ffmpeg_path()
        out = {"ffmpeg": bool(ff), "encoders": {}}
        if ff:
            res = {}
            def probe(c, ch):
                res[(c, ch)] = _try_encode(ff, c, ch)
            ts = [threading.Thread(target=probe, args=(c, ch)) for c in CODECS
                  for ch in (["yuv420p", "yuv444p"] if c in HAS_444 else ["yuv420p"])]
            [t.start() for t in ts]
            [t.join() for t in ts]
            for c in CODECS:
                out["encoders"][c] = {"ok": res.get((c, "yuv420p"), False), "c444": res.get((c, "yuv444p"), False)}
        _caps = out
        return out


# ---------------------------------------------------------------- carpeta de los clips
def default_dir():
    """Vídeos\\CS2 FerniPlayer (la carpeta Vídeos de Windows, aunque la hayas movido)."""
    videos = None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            videos = os.path.expandvars(winreg.QueryValueEx(k, "My Video")[0])
    except OSError:
        pass
    return Path(videos or Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Videos") / "CS2 FerniPlayer"


def clips_dir():
    """Carpeta de los clips 2D (ver saves.py)."""
    d = Path(db.get_setting("clips_dir") or default_dir())
    try:
        if not DIR_FILE.is_file() or DIR_FILE.read_text(encoding="utf-8") != str(d):
            DIR_FILE.write_text(str(d), encoding="utf-8")
    except OSError:
        pass
    return d


def set_clips_dir(path):
    if path is None:
        db.ex("DELETE FROM settings WHERE key='clips_dir'")
    else:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        db.set_setting("clips_dir", str(p))
    return clips_dir()


def choose_dir():
    """Diálogo de Windows para elegir carpeta (encima de todo). None si se cancela."""
    cur = clips_dir()
    ps = ("Add-Type -AssemblyName System.Windows.Forms;"
          "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false};"
          "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
          "$d.Description='Carpeta donde se guardan los clips de CS2 STATS';"
          "$d.ShowNewFolderButton=$true;$d.SelectedPath=$env:CS2FP_DIR;"
          "if($d.ShowDialog($o) -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;$d.SelectedPath}")
    env = dict(os.environ, CS2FP_DIR=str(cur if cur.exists() else cur.parent))
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, timeout=600,
                       env=env, creationflags=NO_WINDOW)
    out = r.stdout.decode("utf-8", "replace").strip()
    return set_clips_dir(out) if out else None


VIDEO_EXT = (".mp4", ".webm", ".mkv")


def safe_name(name):
    """Nombre de archivo seguro (sin carpetas ni caracteres prohibidos), .mp4 (o .webm si lo era)."""
    p = Path(str(name or "clip"))
    ext = p.suffix.lower() if p.suffix.lower() in VIDEO_EXT else ".mp4"
    stem = p.stem if p.suffix.lower() in VIDEO_EXT else p.name
    stem = "".join(c for c in stem if c.isalnum() or c in " ._-()").strip(" .")[:100] or "clip"
    return stem + ext


def unique_path(folder, name):
    base = Path(safe_name(name))
    p = Path(folder) / base
    i = 2
    while p.exists():
        p = p.with_name(f"{base.stem} ({i}){base.suffix}")
        i += 1
    return p


def clip_file(name):
    """Un vídeo de la carpeta de clips (para la vista previa); None si no está ahí."""
    d = clips_dir()
    p = d / Path(str(name)).name
    return p if p.suffix.lower() in VIDEO_EXT and p.is_file() else None


def reveal(name=None):
    """Abre la carpeta en el Explorador (con el vídeo seleccionado si se indica)."""
    d = clips_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = clip_file(name) if name else None
    subprocess.Popen(["explorer", f"/select,{f}"] if f else ["explorer", str(d)])


def save_upload(name, stream, length):
    """Guarda en la carpeta un vídeo hecho en el navegador (modo de reserva, sin NVENC)."""
    d = clips_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = unique_path(d, name)
    left = length
    with open(p, "wb") as f:
        while left > 0:
            c = stream.read(min(left, 4 << 20))
            if not c:
                break
            f.write(c)
            left -= len(c)
    if left:
        p.unlink(missing_ok=True)
        raise IOError("El vídeo llegó incompleto")
    return {"name": p.name, "path": str(p), "size": p.stat().st_size}


def desktop_encoder():
    """Puerto del codificador en Rust de la app de escritorio, si está abierta (más rápido que el de Python)."""
    import json
    try:
        port = int(json.loads((DATA_DIR / "desktop_app.json").read_text(encoding="utf-8")).get("clip_ws_port") or 0)
    except (OSError, ValueError, TypeError):
        return None
    if not port:
        return None
    with socket.socket() as s:
        s.settimeout(0.3)
        return port if s.connect_ex(("127.0.0.1", port)) == 0 else None


def _cleanup():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for p in LOG_DIR.glob("*.log"):
        try:
            if now - p.stat().st_mtime > MAX_AGE:
                p.unlink(missing_ok=True)
        except OSError:
            pass


class Job:
    def __init__(self, w, h, args, path, gop, job_id, log):
        self.id = job_id
        self.w, self.h, self.gop = w, h, gop
        self.frame_bytes = w * h * 4
        self.path = path
        self.log = log
        self.frames = 0
        self.done = False
        self.error = None
        self.turn = threading.Condition()
        self.write_s = 0.0          # tiempo esperando a ffmpeg (si se acerca al total, el cuello es ffmpeg)
        self.ws_idle = threading.Event()
        self.ws_idle.set()
        self.t0 = time.time()
        self._logf = open(self.log, "wb")
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._logf,
                                     creationflags=NO_WINDOW)

    def log_tail(self):
        try:
            return self.log.read_text(encoding="utf-8", errors="replace").strip()[-400:]
        except OSError:
            return ""

    def serve_ws(self, s):
        """Recibe los fotogramas por WebSocket (un mensaje binario = un fotograma RGBA) y los pasa a ffmpeg.
        Chromium parte cada mensaje en trozos de 64 KB: cada trozo se desenmascara y va directo a ffmpeg.
        Tras cada fotograma completo responde «ok» (así la página no se adelanta demasiado)."""
        # Un hilo recibe el fotograma entero en un búfer y otro lo escribe en ffmpeg: recibir y codificar se solapan
        bufs = [bytearray(self.frame_bytes) for _ in range(3)]
        free, full = queue.Queue(), queue.Queue()
        for b in bufs:
            free.put(b)

        def writer():
            while True:
                b = full.get()
                if b is None:
                    return
                try:
                    if not self.error:
                        t = time.perf_counter()
                        self.proc.stdin.write(b)
                        self.write_s += time.perf_counter() - t
                except (OSError, ValueError) as e:
                    self.error = f"ffmpeg se detuvo: {self.log_tail() or e}"
                free.put(b)

        wt = threading.Thread(target=writer, daemon=True)
        wt.start()
        self.ws_idle.clear()
        try:
            self._ws_loop(s, free, full)
        finally:
            full.put(None)
            wt.join(timeout=300)
            self.ws_idle.set()   # todo escrito en ffmpeg: ya se puede cerrar

    def _ws_loop(self, s, free, full):
        hdr = bytearray(8)
        cur, in_msg = None, 0
        while True:
            h = _recv_exact(s, 2, hdr)
            fin, op, masked, n = h[0] & 0x80, h[0] & 0x0F, h[1] & 0x80, h[1] & 0x7F   # antes de reutilizar hdr
            if n == 126:
                n = struct.unpack(">H", _recv_exact(s, 2, hdr))[0]
            elif n == 127:
                n = struct.unpack(">Q", _recv_exact(s, 8, hdr))[0]
            if not masked:
                raise ValueError("mensaje sin máscara")
            mask = bytes(_recv_exact(s, 4, hdr))
            if op == 8:          # la página cierra
                return
            if op not in (0, 2) or in_msg + n > self.frame_bytes:
                raise ValueError("fotograma no válido")
            if self.error or self.done:
                raise RuntimeError(self.error or "el vídeo ya está cerrado")
            if cur is None:
                cur = free.get()
            data = _recv_exact(s, n, memoryview(cur)[in_msg:])
            _unmask(data, mask)
            in_msg += n
            if fin:
                if in_msg != self.frame_bytes:
                    raise ValueError(f"El fotograma mide {in_msg} bytes y debería medir {self.frame_bytes}")
                full.put(cur)
                cur, in_msg = None, 0
                self.frames += 1
                s.sendall(b"\x81\x02ok")

    def finish(self):
        self.ws_idle.wait(timeout=300)   # que el WebSocket haya pasado a ffmpeg todo lo recibido
        if self.error:
            raise RuntimeError(self.error)
        with self.turn:
            self.done = True
            self.turn.notify_all()
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            rc = self.proc.wait(timeout=300)
        finally:
            self._logf.close()
        if rc != 0 or not self.path.is_file():
            raise RuntimeError(f"ffmpeg terminó con error ({rc}): {self.log_tail()}")
        return {"id": self.id, "name": self.path.name, "path": str(self.path), "size": self.path.stat().st_size,
                "frames": self.frames,
                "keys": -(-self.frames // self.gop), "seconds": round(time.time() - self.t0, 1),
                "ffmpeg_wait": round(self.write_s, 1)}

    def cancel(self):
        with self.turn:
            self.done = True
            self.error = "cancelado"
            self.turn.notify_all()
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass
        self._logf.close()
        for p in (self.path, self.log):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def start(o):
    ff = ffmpeg_path()
    if not ff:
        raise RuntimeError("No encuentro ffmpeg")
    w, h = int(o.get("width", 0)), int(o.get("height", 0))
    if not (16 <= w <= 4096 and 16 <= h <= 4096) or w % 2 or h % 2:
        raise ValueError("Tamaño de vídeo no válido")
    codec = o.get("codec") if o.get("codec") in CODECS else "h264"
    chroma = "yuv444p" if o.get("chroma") == "444" and codec in HAS_444 else "yuv420p"
    gop_s = float(o.get("gop", 1) or 0)
    gop = 1 if gop_s <= 0 else max(1, round(gop_s * FPS))
    _cleanup()
    for j in list(_jobs.values()):     # solo un vídeo a la vez: si había otro a medias, se cancela
        if not j.done:
            j.cancel()
    folder = clips_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = unique_path(folder, o.get("name"))
    job_id = uuid.uuid4().hex
    args = [ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-framerate", str(FPS), "-i", "pipe:0",
            # RGB → YUV en el procesador con la matriz BT.709 y rango de vídeo (lo que esperan VLC y los reproductores)
            "-filter_threads", "16",
            "-vf", f"scale=out_color_matrix=bt709:out_range=tv:threads=0:flags=accurate_rnd+full_chroma_int,format={chroma}",
            "-c:v", CODECS[codec], "-preset", "p7", "-tune", "hq"]
    if codec == "h264":
        args += ["-profile:v", "high444p" if chroma == "yuv444p" else "high"]
    elif codec == "hevc":
        args += ["-profile:v", "rext" if chroma == "yuv444p" else "main"]
    if o.get("rc") == "bitrate":
        mbps = max(1, min(300, float(o.get("mbps") or 16)))
        args += ["-rc", "vbr", "-multipass", "fullres", "-b:v", f"{mbps:g}M", "-maxrate", f"{mbps * 1.5:g}M",
                 "-bufsize", f"{mbps * 2:g}M"]
    else:
        qp = max(0, min(51, int(o.get("qp", 16))))
        # Calidad constante; los fotogramas clave algo más finos (de ellos copian los demás), salvo si todos son clave
        args += ["-rc", "constqp", "-init_qpI", str(max(0, qp - 2) if gop > 1 else qp), "-init_qpP", str(qp),
                 "-init_qpB", str(min(51, qp + 1))]
    if gop == 1:
        args += ["-bf", "0"]
    # Puntos de salto exactos: un fotograma clave (IDR) cada «gop» fotogramas
    args += ["-g", str(gop), "-forced-idr", "1", "-force_key_frames", f"expr:eq(mod(n,{gop}),0)",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
             "-movflags", "+faststart", str(path)]
    job = Job(w, h, args, path, gop, job_id, LOG_DIR / f"{job_id}.log")
    with _jobs_lock:
        _jobs[job.id] = job
    return {"id": job.id, "name": path.name, "codec": codec, "chroma": chroma[3:6], "gop": gop, "ws_port": ws_port()}


# ---------------------------------------------------------------- WebSocket para recibir los fotogramas
# fetch() sube unos 240 MB/s desde Chromium/WebView2; un WebSocket, unos 750 MB/s (medido): 1080p60 más rápido que
# tiempo real. Escucha solo en 127.0.0.1, en un puerto libre, y solo acepta la página de la propia app (Origin) con el
# identificador aleatorio de un vídeo en marcha.
_ws_port = None
_ws_lock = threading.Lock()
WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _recv_exact(s, n, buf):
    view = memoryview(buf)[:n]
    got = 0
    while got < n:
        k = s.recv_into(view[got:], n - got)
        if not k:
            raise EOFError
        got += k
    return view


def _unmask(view, mask):
    # XOR de todo el bloque de una vez como un entero grande (sin numpy y casi igual de rápido)
    n = len(view)
    if n:
        key = (bytes(mask) * (n // 4 + 1))[:n]
        view[:] = (int.from_bytes(view, "little") ^ int.from_bytes(key, "little")).to_bytes(n, "little")


def _ws_conn(s):
    from .config import PORT
    try:
        s.settimeout(30)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
        req = b""
        while b"\r\n\r\n" not in req:
            c = s.recv(4096)
            if not c or len(req) > 16384:
                return
            req += c
        lines = req.split(b"\r\n")
        path = lines[0].split(b" ")[1].decode("latin-1") if len(lines[0].split(b" ")) > 1 else ""
        hd = {k.strip().lower(): v.strip() for k, v in (l.split(b":", 1) for l in lines[1:] if b":" in l)}
        o = urlparse(hd.get(b"origin", b"").decode("latin-1"))
        job = get(path.strip("/"))
        key = hd.get(b"sec-websocket-key")
        if o.hostname not in ("127.0.0.1", "localhost") or o.port != PORT or not job or job.done or not key:
            s.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return
        acc = base64.b64encode(hashlib.sha1(key + WS_GUID).digest())
        s.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        s.settimeout(120)
        try:
            job.serve_ws(s)
        except EOFError:
            pass
        except Exception as e:  # se lo dice a la página y cierra
            msg = ("err:" + str(e))[:120].encode("utf-8", "replace")
            try:
                s.sendall(bytes([0x81, len(msg)]) + msg)
            except OSError:
                pass
    except OSError:
        pass
    finally:
        s.close()


def _ws_accept(srv):
    while True:
        c, _ = srv.accept()
        threading.Thread(target=_ws_conn, args=(c,), daemon=True).start()


def ws_port():
    global _ws_port
    with _ws_lock:
        if _ws_port is None:
            srv = socket.socket()
            srv.bind(("127.0.0.1", 0))
            srv.listen(4)
            _ws_port = srv.getsockname()[1]
            threading.Thread(target=_ws_accept, args=(srv,), daemon=True, name="clipenc-ws").start()
        return _ws_port


def get(job_id):
    with _jobs_lock:
        return _jobs.get(job_id)


def finish(job_id):
    j = get(job_id)
    if not j:
        raise KeyError(job_id)
    return j.finish()


def cancel(job_id):
    j = get(job_id)
    if j:
        j.cancel()
        with _jobs_lock:
            _jobs.pop(job_id, None)

