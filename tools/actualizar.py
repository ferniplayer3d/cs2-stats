"""Actualizador de CS2 STATS: se ejecuta FUERA de la app (lo lanza cs2stats/updater.py).

1. Espera a que la app y su servidor se cierren (la app recibe «--salir»).
2. Actualización de código (--nueva): guarda los archivos actuales en <datos>\\anterior, copia los
   nuevos encima y, si algo falla, deja los anteriores. Nunca toca python\\, seed\\ ni tools\\ffmpeg.
3. Instalador completo (--instalador): lo abre (el instalador ya sustituye todo).
4. Vuelve a abrir la app.

Solo usa la librería estándar: no depende del código que está sustituyendo. Registro en
<datos>\\actualizar.log.
"""
import argparse
import ctypes
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Lo que se sustituye en una actualización de código (todo lo demás de la carpeta se queda)
CODE = ["app.py", "LEEME.md", "LICENSE", "AVISOS-DE-TERCEROS.md", "cs2stats", "static", "tools/vigilante.pyw",
        "tools/actualizar.py"]
DETACHED = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--datos", required=True)
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--puerto", type=int, default=3030)
    ap.add_argument("--version", default="?")
    ap.add_argument("--nueva")
    ap.add_argument("--exe")
    ap.add_argument("--instalador")
    a = ap.parse_args()
    datos = Path(a.datos)
    datos.mkdir(parents=True, exist_ok=True)
    logf = open(datos / "actualizar.log", "a", encoding="utf-8")

    def log(*m):
        logf.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} " + " ".join(map(str, m)) + "\n")
        logf.flush()

    log(f"=== actualizar a {a.version} (app {a.app})")
    if not _wait_closed(a.pid, a.puerto, a.exe, timeout=60):
        log("la app no se cerró en 60 s: no se toca nada")
        return _relaunch(a.exe, log)
    if a.instalador:
        log("abriendo el instalador", a.instalador)
        subprocess.Popen([a.instalador], creationflags=DETACHED, close_fds=True)
        return
    if a.nueva:
        try:
            _swap(Path(a.app), Path(a.nueva), datos / "anterior", log)
            (datos / "ultima_actualizacion.txt").write_text(f"{a.version} {datetime.now():%Y-%m-%d %H:%M}\n")
            log("hecho")
        except Exception as e:   # noqa: BLE001
            log("ERROR:", repr(e))
    _relaunch(a.exe, log)


def _alive(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE
    if not h:
        return False
    try:
        return ctypes.windll.kernel32.WaitForSingleObject(h, 0) == 0x102   # WAIT_TIMEOUT: sigue vivo
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def _port_busy(port):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _exe_running(exe):
    if not exe:
        return False
    name = Path(exe).name
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], capture_output=True, text=True,
                         creationflags=0x08000000).stdout
    return name.lower() in out.lower()


def _wait_closed(pid, port, exe, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not _alive(pid) and not _port_busy(port) and not _exe_running(exe):
            time.sleep(1)   # que Windows suelte los archivos
            return True
        time.sleep(0.5)
    return False


def _swap(app, new, old, log):
    shutil.rmtree(old, ignore_errors=True)
    old.mkdir(parents=True)
    moved = []
    try:
        for rel in CODE:
            src, dst, bak = new / rel, app / rel, old / rel
            if not src.exists():
                continue
            if dst.exists():
                bak.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(bak))
                moved.append(rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            log("actualizado", rel)
    except Exception:
        log("fallo: se vuelven a poner los archivos anteriores")
        for rel in CODE:
            dst, bak = app / rel, old / rel
            if bak.exists():
                if dst.is_dir():
                    shutil.rmtree(dst, ignore_errors=True)
                elif dst.exists():
                    dst.unlink()
                shutil.move(str(bak), str(dst))
        raise
    shutil.rmtree(new, ignore_errors=True)


def _relaunch(exe, log):
    if exe and Path(exe).is_file():
        subprocess.Popen([exe], cwd=str(Path(exe).parent), creationflags=DETACHED, close_fds=True)
        log("app abierta de nuevo")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:   # noqa: BLE001 — pythonw no tiene consola: que quede algo escrito
        Path(sys.argv[0]).with_suffix(".error.txt").write_text(repr(e), encoding="utf-8")
