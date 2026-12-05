"""Vigilante de CS2: arranca CS2 STATS en cuanto abres CS2.

Se ejecuta sin ventana al iniciar Windows (acceso directo en la carpeta Inicio, que la app crea o
quita desde Configuración). Cada pocos segundos mira si cs2.exe está abierto y, si la app no está
funcionando (puerto 3030 libre), la lanza sin tapar el juego: la app de escritorio, oculta en la
bandeja, si está instalada (data\\desktop_app.json); si no, iniciar.bat minimizado y sin navegador.
La app sigue abierta al cerrar CS2 (así puede descargar la demo de la partida).

Para pararlo: desactívalo en Configuración (crea data\\vigilante.off y el vigilante se cierra solo).

Abrir la página (Configuración → «Abrir la página»), guardado en data\\autostart.json:
  "close" -> al cerrar CS2 (por defecto)   "open" -> al abrir CS2   "never" -> nunca
"""
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cs2stats.config import DATA_DIR as DATA  # noqa: E402  (en la versión instalada, los datos van aparte)
OFF = DATA / "vigilante.off"
LOG = DATA / "vigilante.log"
LOCK_PORT = 30399      # solo un vigilante a la vez
APP_PORT = 3030
EVERY = 5              # segundos entre comprobaciones
NO_WINDOW = 0x08000000


def log(msg):
    try:
        DATA.mkdir(exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.write_text("")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def cs2_running():
    # Solo lee la lista de procesos de Windows: no abre ni toca el proceso de CS2 (ver cs2stats/procs.py)
    from cs2stats.procs import is_running
    return is_running("cs2.exe")


def app_running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", APP_PORT)) == 0


CONF = DATA / "autostart.json"
URL = f"http://127.0.0.1:{APP_PORT}/"


def browser_mode():
    try:
        m = json.loads(CONF.read_text(encoding="utf-8")).get("browser")
    except (OSError, ValueError):
        m = None
    return m if m in ("close", "open", "never") else "close"


def desktop_exe():
    """La app de escritorio (Tauri) anota su ruta en data\\desktop_app.json cada vez que arranca."""
    try:
        exe = Path(json.loads((DATA / "desktop_app.json").read_text(encoding="utf-8"))["exe"])
        return exe if exe.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def launch_desktop(exe, hidden):
    # Proceso independiente: la app sigue abierta aunque el vigilante se reinicie
    from cs2stats.autostart import spawn_detached
    spawn_detached([str(exe)] + (["--oculta"] if hidden else []), exe.parent)


def open_page():
    exe = desktop_exe()
    if exe:
        launch_desktop(exe, hidden=False)  # si ya está en la bandeja, solo se muestra (instancia única)
        return
    from cs2stats.browser import open_url
    open_url(URL)  # en Chrome si está instalado


TOAST = {
    "close": "Registrando tu partida en segundo plano. Al cerrar CS2 se abrirán tus estadísticas.",
    "open": "Registrando tu partida. Abriendo tus estadísticas…",
    "never": "Registrando tu partida en segundo plano. Ábrela cuando quieras desde la bandeja de Windows.",
}


def notify_started(mode):
    try:
        from cs2stats.winnotify import toast
        toast("CS2 STATS en marcha", TOAST.get(mode, TOAST["close"]))
    except Exception as e:
        log(f"sin aviso: {e}")


def start_app(open_browser=False):
    """open_browser: mostrar la app (o la página) al arrancar."""
    exe = desktop_exe()
    if exe:  # app de escritorio: arranca el servidor ella misma; oculta en la bandeja salvo que toque abrirla
        launch_desktop(exe, hidden=not open_browser)
        return
    env = dict(os.environ)
    if open_browser:
        env.pop("CS2STATS_NO_BROWSER", None)  # la propia app abre la página al arrancar
    else:
        env["CS2STATS_NO_BROWSER"] = "1"
    # Ventana de consola minimizada (como iniciar.bat): se puede cerrar cuando quieras.
    # «start» la crea como proceso aparte: la app sigue aunque el vigilante se reinicie.
    subprocess.Popen(["cmd", "/c", "start", "CS2 STATS", "/min", str(ROOT / "iniciar.bat")],
                     cwd=str(ROOT), env=env, creationflags=NO_WINDOW)


def restart_self(lock):
    """Si se actualiza este archivo, el vigilante se reinicia solo con la versión nueva."""
    log("vigilante actualizado: me reinicio")
    lock.close()
    from cs2stats.autostart import spawn_detached
    spawn_detached([sys.executable, str(Path(__file__).resolve()), "--reinicio"], ROOT)


def main():
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        return  # ya hay otro vigilante funcionando
    me = Path(__file__).resolve()
    version = me.stat().st_mtime
    log(f"vigilante iniciado (abrir la página: {browser_mode()})")
    was_running = None
    # Una sola vez por sesión de CS2: si cierras la app con el juego abierto, no se vuelve a abrir
    # hasta la próxima vez que abras CS2. Tras reiniciarse por una actualización, la sesión en curso
    # cuenta como ya atendida.
    handled = "--reinicio" in sys.argv and cs2_running()
    while True:
        if OFF.exists():
            log("desactivado desde la app: me cierro")
            return
        try:
            if me.stat().st_mtime != version:
                restart_self(lock)
                return
            mode = browser_mode()
            running = cs2_running()
            if running and not handled:
                handled = True
                if not app_running():
                    log(f"CS2 abierto: arranco la app{' y abro la página' if mode == 'open' else ''}")
                    start_app(open_browser=(mode == "open"))
                    notify_started(mode)
                elif mode == "open" and was_running is False:
                    log("CS2 abierto (la app ya estaba funcionando): abro la página")
                    open_page()
            if was_running and not running:
                handled = False  # sesión terminada: la próxima vez que abras CS2 vuelve a actuar
                if mode == "close" and app_running():
                    log("CS2 cerrado: abro la página")
                    open_page()
            was_running = running
        except Exception as e:
            log(f"error: {e}")
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
    sys.exit(0)
