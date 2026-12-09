"""Librerías que no van en el instalador y se descargan la primera vez que hacen falta.

Ahora solo las del traductor sin internet de las noticias (ctranslate2 y sentencepiece, unos 70 MB ya
instaladas): la mayoría de usuarios no las usa nunca. Se bajan de PyPI (el repositorio oficial de
paquetes de Python) en su versión exacta, se comprueba el SHA-256 de cada archivo y se descomprimen en
data\\librerias\\py312. En la copia del proyecto (con .venv) ya están instaladas y no se baja nada.
"""
import hashlib
import importlib
import os
import sys
import threading
import urllib.request
import zipfile

from . import config

LIB_DIR = config.DATA_DIR / "librerias" / f"py{sys.version_info[0]}{sys.version_info[1]}"
_PYPI = "https://files.pythonhosted.org/packages/"

# Ruedas exactas (Python 3.12, Windows de 64 bits), las mismas que hay en el .venv
WHEELS = {
    "translator": [
        ("ctranslate2", _PYPI + "b0/d5/2c4ce0e6fc0203d64009aaa4b58ca6da877597d42d1c16054082735bba1f/"
                                "ctranslate2-4.9.1-cp312-cp312-win_amd64.whl",
         23105665, "627aeb62a3a5a27266f9ebae820189c12eea8db713c8c202ea331c9ec47effcf"),
        ("sentencepiece", _PYPI + "b5/78/47be22c27976afed9f88cb9bcdb225abb37991c1ff442a9234e64e7a3d23/"
                                  "sentencepiece-0.2.3-cp312-cp312-win_amd64.whl",
         1655435, "972af959c63cde446210a8935524806820c253afa4b0a97d83c206b857085f44"),
    ],
}

_lock = threading.Lock()


def _add_path():
    p = str(LIB_DIR)
    if LIB_DIR.is_dir() and p not in sys.path:
        sys.path.append(p)
        for d in [LIB_DIR, *LIB_DIR.glob("*.libs"), *(LIB_DIR / n for n in ("ctranslate2", "sentencepiece"))]:
            if d.is_dir() and hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(d))
        importlib.invalidate_caches()


def _importable(mod):
    _add_path()
    try:
        importlib.import_module(mod)
        return True
    except ImportError:
        return False


def ensure(group):
    """Deja importables las librerías del grupo; las descarga si faltan. Lanza RuntimeError si no puede."""
    with _lock:
        missing = [w for w in WHEELS[group] if not _importable(w[0])]
        if not missing:
            return
        LIB_DIR.mkdir(parents=True, exist_ok=True)
        for mod, url, size, sha in missing:
            tmp = LIB_DIR.parent / f"_{mod}.whl.part"
            try:
                h = hashlib.sha256()
                req = urllib.request.Request(url, headers={"User-Agent": "CS2-STATS"})
                with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                    for b in iter(lambda: r.read(1 << 20), b""):
                        f.write(b)
                        h.update(b)
                if h.hexdigest() != sha:
                    raise RuntimeError(f"la descarga de {mod} no coincide con su SHA-256")
                root = LIB_DIR.resolve()
                with zipfile.ZipFile(tmp) as z:
                    for n in z.namelist():
                        if not str((root / n).resolve()).startswith(str(root)):
                            raise RuntimeError(f"ruta no válida en {mod}: {n}")
                    z.extractall(root)
            except OSError as e:
                raise RuntimeError(f"no se pudo descargar {mod}: {e}") from e
            finally:
                try:
                    tmp.unlink()
                except OSError:
                    pass
        _add_path()
        for mod, *_ in missing:
            importlib.import_module(mod)
