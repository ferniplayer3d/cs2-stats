"""Arranque automático con CS2: acceso directo del vigilante en la carpeta Inicio de Windows."""
import os
import socket
import subprocess
import sys
from pathlib import Path

from .config import DATA_DIR, ROOT

STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
LINK = STARTUP / "CS2 FerniPlayer (vigilante).lnk"
SCRIPT = ROOT / "tools" / "vigilante.pyw"
PYTHONW = Path(sys.executable).with_name("pythonw.exe")   # el del .venv o el de la versión instalada
OFF = DATA_DIR / "vigilante.off"
NO_WINDOW = 0x08000000


# Proceso independiente: sin consola y fuera del grupo/trabajo de quien lo lanza, para que siga vivo
# aunque se cierre la ventana de la app o el programa que lo arrancó.
DETACHED_PROCESS, NEW_GROUP, BREAKAWAY = 0x00000008, 0x00000200, 0x01000000


def spawn_detached(args, cwd):
    for flags in (DETACHED_PROCESS | NEW_GROUP | BREAKAWAY, DETACHED_PROCESS | NEW_GROUP):
        try:
            return subprocess.Popen(args, cwd=str(cwd), creationflags=flags, close_fds=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            continue  # algunos entornos no permiten «escaparse» del trabajo: se lanza sin esa opción
    return None


def watcher_running():
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", 30399))  # si se puede ocupar el puerto, el vigilante no está
            return False
        except OSError:
            return True


CONF = DATA_DIR / "autostart.json"
BROWSER_MODES = ("close", "open", "never")   # abrir la página: al cerrar CS2 | al abrir CS2 | nunca


def browser_mode():
    import json
    try:
        m = json.loads(CONF.read_text(encoding="utf-8")).get("browser")
    except (OSError, ValueError):
        m = None
    return m if m in BROWSER_MODES else "close"


def set_browser_mode(mode):
    import json
    if mode not in BROWSER_MODES:
        raise ValueError("Opción no válida")
    CONF.write_text(json.dumps({"browser": mode}), encoding="utf-8")  # el vigilante lo lee en cada vuelta
    return mode


def status():
    return {"enabled": LINK.exists(), "running": watcher_running(), "link": str(LINK), "browser": browser_mode()}


def _ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def enable():
    if not PYTHONW.exists():
        raise FileNotFoundError(f"No encuentro {PYTHONW}")
    STARTUP.mkdir(parents=True, exist_ok=True)
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_ps_quote(LINK)});"
          f"$s.TargetPath={_ps_quote(PYTHONW)};$s.Arguments={_ps_quote(chr(34) + str(SCRIPT) + chr(34))};"
          f"$s.WorkingDirectory={_ps_quote(ROOT)};$s.Description='Arranca CS2 STATS al abrir CS2';$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                       timeout=30, creationflags=NO_WINDOW)
    if not LINK.exists():
        raise RuntimeError((r.stderr or "no se pudo crear el acceso directo").strip()[-300:])
    OFF.unlink(missing_ok=True)
    if not watcher_running():  # que funcione ya, sin reiniciar Windows
        spawn_detached([str(PYTHONW), str(SCRIPT)], ROOT)
    return status()


def disable():
    LINK.unlink(missing_ok=True)
    OFF.write_text("desactivado desde la app")  # el vigilante lo ve y se cierra solo
    return status()
