"""Capturas de los lineups que se descargan por mapa (en vez de ir dentro del instalador).

Dónde: en la release «lineups» del mismo repositorio de la app (version.REPO), marcada como pre-release
para que nunca sea la «última versión» que mira el actualizador. Lleva:
- lineups.json: {"datos": {"v": n, "maps": {mapa: {"file", "sha256", "size", "n"}}}, "firma": hex},
  firmado con la misma clave que las actualizaciones (Ed25519, version.PUBLIC_KEY);
- lineups-<mapa>.zip: las capturas del mapa en WebP (<id>_zoom.webp y <id>_wide.webp).

Cómo: al abrir un mapa en «Lineups», si le faltan capturas o el índice trae una versión nueva de ese
mapa, se descarga su zip en segundo plano (comprobando el SHA-256 firmado) y se descomprime en
data\\lineups-descargados\\<mapa>\\. Las capturas que haga el usuario en CS2 (data\\lineups) mandan
sobre las descargadas. Sin conexión, la app sigue con lo que ya tenga.

Lo publica tools\\publicar_lineups.py.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.request
import zipfile

from . import config, ed25519, version

PACK_DIR = config.DATA_DIR / "lineups-descargados"
STATE = PACK_DIR / "instalados.json"          # {mapa: sha256 del zip instalado}
UA = "CS2-STATS-lineups"
INDEX_EVERY_S = 6 * 3600
NAME_RE = re.compile(r"^[0-9a-f]{16}_(zoom|wide)\.webp$")

_lock = threading.Lock()
_index = {"data": None, "at": 0, "error": None}
_jobs = {}                                      # mapa -> {"state": "running|done|error", "pct", "error"}


def _base_url():
    # CS2STATS_LINEUPS_URL: solo para probar con un servidor local (el índice tiene que ir firmado igual)
    return os.environ.get("CS2STATS_LINEUPS_URL") or (
        f"https://github.com/{version.REPO}/releases/download/lineups/" if version.REPO else "")


def _get(url, timeout=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout)


def verify_index(raw):
    """Datos de lineups.json si la firma es buena; si no, ValueError."""
    m = json.loads(raw)
    datos, firma = m.get("datos"), m.get("firma")
    if not isinstance(datos, dict) or not firma:
        raise ValueError("lineups.json no tiene el formato esperado")
    msg = json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if not ed25519.verify(bytes.fromhex(version.PUBLIC_KEY), msg, bytes.fromhex(firma)):
        raise ValueError("la firma de lineups.json no es válida")
    return datos


def index(force=False):
    """El índice de la release (en memoria unas horas). None si no hay conexión o no se pudo leer."""
    base = _base_url()
    if not base:
        return None
    with _lock:
        fresh = _index["data"] is not None and time.time() - _index["at"] < INDEX_EVERY_S
        failed_recently = _index["error"] and time.time() - _index["at"] < 300
        if (fresh or failed_recently) and not force:
            return _index["data"]
    try:
        with _get(base + "lineups.json", timeout=15) as r:
            data = verify_index(r.read())
        err = None
    except Exception as e:  # noqa: BLE001 — sin conexión se sigue con lo que haya
        data, err = None, str(e)
    with _lock:
        _index.update(data=data or _index["data"], at=time.time(), error=err)
        return _index["data"]


def _installed():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def map_dir(mp):
    return PACK_DIR / mp


def status(mp):
    j = _jobs.get(mp)
    return dict(j) if j else None


def ensure(mp, missing):
    """Lanza la descarga del zip del mapa si hace falta: le faltan capturas (missing > 0) y el índice lo
    tiene, o el índice trae una versión distinta de la instalada. Devuelve el estado de la descarga."""
    j = _jobs.get(mp)
    if j and j["state"] == "running":
        return dict(j)
    have = _installed().get(mp)
    if not missing and not have:
        return status(mp)
    idx = index()
    info = idx and idx.get("maps", {}).get(mp)
    if not info or info["sha256"] == have:
        return status(mp)
    if j and j["state"] == "error" and time.time() - j.get("t", 0) < 300:
        return dict(j)                          # no reintenta en bucle si falla
    _jobs[mp] = {"state": "running", "pct": 0, "error": None, "t": time.time(), "size": info["size"]}
    threading.Thread(target=_download, args=(mp, info), daemon=True, name=f"lineups-{mp}").start()
    return dict(_jobs[mp])


def _download(mp, info):
    job = _jobs[mp]
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PACK_DIR / f"_{mp}.zip.part"
    new = PACK_DIR / f"_{mp}.nuevo"
    try:
        url = _base_url() + info["file"]
        h = hashlib.sha256()
        got = 0
        with _get(url, timeout=60) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                h.update(b)
                got += len(b)
                job["pct"] = min(99, int(got * 100 / max(1, info["size"])))
        if h.hexdigest() != info["sha256"]:
            raise ValueError("el archivo descargado no coincide con el índice firmado")
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir()
        with zipfile.ZipFile(tmp) as z:
            for n in z.namelist():
                base = n.rsplit("/", 1)[-1]
                if not NAME_RE.match(base) or n not in (base, f"{mp}/{base}"):
                    raise ValueError(f"nombre inesperado en el zip: {n}")
                (new / base).write_bytes(z.read(n))
        dst = map_dir(mp)
        old = PACK_DIR / f"_{mp}.viejo"
        shutil.rmtree(old, ignore_errors=True)
        if dst.exists():
            dst.rename(old)
        new.rename(dst)
        shutil.rmtree(old, ignore_errors=True)
        with _lock:
            st = _installed()
            st[mp] = info["sha256"]
            STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
        job.update(state="done", pct=100)
    except Exception as e:  # noqa: BLE001
        job.update(state="error", error=str(e), t=time.time())
        shutil.rmtree(new, ignore_errors=True)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
