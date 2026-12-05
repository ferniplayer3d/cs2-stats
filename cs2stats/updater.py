"""Actualizaciones de la app (apartado «Actualizaciones» de Configuración).

Dónde: en las «releases» del repositorio público version.REPO. La última release lleva:
- actualizacion.json: {"datos": {...}, "firma": hex}. Los datos dicen la versión, las novedades y los
  archivos; la firma (Ed25519, ver ed25519.py) se comprueba con version.PUBLIC_KEY antes de usar nada;
- codigo-<versión>.zip: solo el código (app.py, cs2stats, static, tools): unos MB;
- y, si cambió el «runtime» (Python, librerías o la ventana), el instalador completo.

Cómo: busca al arrancar y cada 6 h, y solo avisa (la página enseña «Hay una versión nueva»). Al pulsar
«Actualizar ahora» descarga, comprueba el SHA-256 firmado, descomprime en data\\updates\\nueva y lanza
tools\\actualizar.py fuera de la app: cierra la ventana («--salir»), espera a que se cierre, copia los
archivos (guardando los anteriores en data\\updates\\anterior para volver atrás si algo falla) y la abre.

Solo en la versión instalada: en la del proyecto (X:\\APP CS2, con Git) solo se informa.
"""
import hashlib
import json
import os
import shutil
import threading
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from . import config, ed25519, version

UPD_DIR = config.DATA_DIR / "updates"
UA = "CS2-STATS-actualizador"
EVERY_HOURS = 6

state = {"current": version.VERSION, "runtime": version.RUNTIME, "repo": version.REPO or os.environ.get("CS2STATS_UPDATE_URL", ""),
         "installed": config.INSTALLED, "checked_at": None, "error": None, "latest": None,
         "phase": None, "pct": 0, "message": None}
_lock = threading.Lock()


def _manifest_url():
    # CS2STATS_UPDATE_URL: solo para probar con un servidor local (los archivos tienen que ir firmados igual)
    return os.environ.get("CS2STATS_UPDATE_URL") or         f"https://github.com/{version.REPO}/releases/latest/download/actualizacion.json"


def _enabled():
    return bool(version.REPO or os.environ.get("CS2STATS_UPDATE_URL"))


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def verify_manifest(raw):
    """Devuelve los datos de actualizacion.json si la firma es buena; si no, lanza ValueError."""
    m = json.loads(raw)
    datos, firma = m.get("datos"), m.get("firma")
    if not isinstance(datos, dict) or not firma:
        raise ValueError("actualizacion.json no tiene el formato esperado")
    msg = json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if not ed25519.verify(bytes.fromhex(version.PUBLIC_KEY), msg, bytes.fromhex(firma)):
        raise ValueError("la firma de la actualización no es válida: no se instala")
    return datos


def _kind(datos):
    """'codigo' (basta con cambiar el código) o 'instalador' (cambió Python, librerías o la ventana)."""
    return "instalador" if int(datos.get("runtime", 1)) > version.RUNTIME else "codigo"


def check():
    """Mira si hay versión nueva. Devuelve el estado."""
    if not _enabled():
        state.update(error=None, latest=None, checked_at=None)
        return status()
    try:
        with _get(_manifest_url()) as r:
            datos = verify_manifest(r.read())
        newer = version.parse(datos.get("version")) > version.parse(version.VERSION)
        state.update(error=None, checked_at=datetime.now().isoformat(timespec="seconds"),
                     latest=dict(datos, kind=_kind(datos)) if newer else None)
    except Exception as e:   # noqa: BLE001 — sin internet, GitHub caído…: se reintenta más tarde
        msg = str(e)
        if "404" in msg:
            msg = "todavía no hay ninguna actualización publicada"
        state.update(error=msg, checked_at=datetime.now().isoformat(timespec="seconds"))
    return status()


def status():
    return dict(state)


def start_background():
    if not _enabled():
        return

    def loop():
        time.sleep(20)   # que la app arranque tranquila
        while True:
            if not state["phase"]:
                check()
            time.sleep(EVERY_HOURS * 3600)
    threading.Thread(target=loop, daemon=True, name="actualizaciones").start()


# ---------------------------------------------------------------- instalar
def _download(url, dest, size=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    with _get(url, timeout=60) as r, open(tmp, "wb") as f:
        total = size or int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            h.update(b)
            got += len(b)
            if total:
                state["pct"] = min(0.99, got / total)
    tmp.replace(dest)
    return h.hexdigest()


def _desktop_exe():
    try:
        exe = Path(json.loads((config.DATA_DIR / "desktop_app.json").read_text(encoding="utf-8"))["exe"])
        return exe if exe.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def start_install():
    """Lo llama «Actualizar ahora». Hace el trabajo en segundo plano; el progreso va en status()."""
    if not config.INSTALLED:
        raise RuntimeError("Esta es la versión del proyecto: se actualiza con Git, no desde aquí")
    lt = state.get("latest")
    if not lt:
        raise RuntimeError("No hay ninguna versión nueva")
    from . import clip3d
    if clip3d.in_match():
        raise RuntimeError("Estás en una partida: actualiza cuando termines")
    if clip3d._job and clip3d._job.get("state") == "running":
        raise RuntimeError("CS2 está ocupado (clip 3D o capturas de lineups): espera a que termine")
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Ya se está actualizando")
    state.update(phase="descargando", pct=0, message=None, error=None)
    threading.Thread(target=_install, args=(lt,), daemon=True, name="actualizar").start()
    return status()


def _install(lt):
    try:
        if lt["kind"] == "instalador":
            _install_full(lt)
        else:
            _install_code(lt)
    except Exception as e:   # noqa: BLE001 — se enseña en la página
        state.update(phase="error", message=str(e))
        _lock.release()


def _install_code(lt):
    f = lt["codigo"]
    zpath = UPD_DIR / f"codigo-{lt['version']}.zip"
    sha = _download(f["url"], zpath, f.get("size"))
    if sha != f["sha256"]:
        raise RuntimeError("El archivo descargado no coincide con el publicado (SHA-256): no se instala")
    state.update(phase="preparando", pct=1)
    new = UPD_DIR / "nueva"
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(zpath) as z:
        for n in z.namelist():   # nada fuera de la carpeta (rutas con .. o absolutas)
            if n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n:
                raise RuntimeError(f"Ruta no permitida en la actualización: {n}")
        z.extractall(new)
    if not (new / "app.py").is_file() or not (new / "cs2stats").is_dir():
        raise RuntimeError("La actualización está incompleta")
    zpath.unlink(missing_ok=True)
    # El actualizador se copia fuera de la carpeta de la app: va a sustituir esos archivos
    helper = UPD_DIR / "actualizar.py"
    shutil.copy2(new / "tools" / "actualizar.py", helper)
    state.update(phase="reiniciando", message=f"Instalando la versión {lt['version']}: la app se cerrará y "
                                              "volverá a abrirse sola en unos segundos.")
    _launch_helper(helper, new, lt["version"])


def _install_full(lt):
    f = lt["instalador"]
    dl = Path.home() / "Downloads"
    dest = (dl if dl.is_dir() else UPD_DIR) / f"CS2 STATS {lt['version']} - instalador.exe"
    sha = _download(f["url"], dest, f.get("size"))
    if sha != f["sha256"]:
        dest.unlink(missing_ok=True)
        raise RuntimeError("El instalador descargado no coincide con el publicado (SHA-256): no se abre")
    state.update(phase="reiniciando", pct=1, message=f"Abriendo el instalador de la versión {lt['version']}…")
    _launch_helper(None, None, lt["version"], installer=dest)


def _launch_helper(helper, new, ver, installer=None):
    """Lanza el actualizador fuera de la app y cierra la app para que pueda cambiar los archivos."""
    import sys
    from .autostart import spawn_detached
    exe = _desktop_exe()
    pyw = Path(sys.executable).with_name("pythonw.exe")
    script = helper or (config.ROOT / "tools" / "actualizar.py")
    if installer:   # el script de esta versión basta: no cambia archivos, solo espera y abre el instalador
        script = UPD_DIR / "actualizar.py"
        UPD_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(config.ROOT / "tools" / "actualizar.py", script)
    args = [str(pyw if pyw.is_file() else sys.executable), str(script),
            "--app", str(config.ROOT), "--datos", str(UPD_DIR), "--pid", str(os.getpid()),
            "--puerto", str(config.PORT), "--version", ver]
    if new:
        args += ["--nueva", str(new)]
    if exe:
        args += ["--exe", str(exe)]
    if installer:
        args += ["--instalador", str(installer)]
    if not spawn_detached(args, UPD_DIR):
        raise RuntimeError("No se pudo lanzar el actualizador")
    time.sleep(1.5)   # que la página reciba el aviso antes de cerrar
    if exe:
        spawn_detached([str(exe), "--salir"], exe.parent)   # cierra la ventana; el servidor se va con ella
    else:
        threading.Timer(1.0, lambda: os._exit(0)).start()   # sin ventana (navegador): se cierra el servidor
