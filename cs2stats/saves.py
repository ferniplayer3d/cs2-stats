"""Dónde se guarda lo que crea la app: una carpeta para cada cosa y, si quieres, el «Guardar como» de Windows.

- Clips 2D  (setting clips_dir; el codificador en Rust de la app la lee de data\\clips_dir.txt, ver clipenc.py)
- Clips 3D  (setting clips3d_dir; sin elegir, la misma que los clips 2D, como antes)
- Tarjetas PNG (setting png_dir; sin elegir, Imágenes\\CS2 FerniPlayer)
- Exportaciones (setting export_dir; Excel, CSV o JSON de tus datos, ver exportar.py)

La primera vez que se guarda algo de cada tipo (o tras «Volver a la carpeta por defecto») sale el selector
de carpeta de Windows para elegirla; desde entonces se guarda ahí directamente.
Con «Preguntar dónde guardar» (setting save_ask, desactivado por defecto) cada vez que se guarda algo sale el
cuadro «Guardar como» de Windows con esa carpeta y un nombre propuesto. Los vídeos se crean en su carpeta
y al terminar se mueven a donde elegiste (el codificador escribe mientras graba).

Los diálogos son los de Windows (PowerShell + Windows Forms), encima de todo, como el de elegir carpeta.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import db
from .i18n import t

NO_WINDOW = 0x08000000
VIDEO_EXT = (".mp4", ".webm", ".mkv")
EXPORT_EXT = (".xlsx", ".zip", ".json")
KINDS = {
    "clips2d": {"label": "Clips 2D", "setting": "clips_dir", "what": "los clips 2D", "ext": VIDEO_EXT},
    "clips3d": {"label": "Clips 3D", "setting": "clips3d_dir", "what": "los clips 3D", "ext": VIDEO_EXT},
    "png": {"label": "Tarjetas PNG", "setting": "png_dir", "what": "las tarjetas PNG", "ext": (".png",)},
    "exports": {"label": "Exportaciones", "setting": "export_dir", "what": "las exportaciones de tus datos", "ext": EXPORT_EXT},
    # Copias de la base de datos (utils_extra.py): sin carpeta elegida no se hacen copias automáticas
    "backups": {"label": "Copias de seguridad", "setting": "backup_dir", "what": "las copias de seguridad",
                "ext": (".db",)},
}
FILTER = {".mp4": "Vídeo MP4 (*.mp4)|*.mp4", ".webm": "Vídeo WebM (*.webm)|*.webm", ".mkv": "Vídeo MKV (*.mkv)|*.mkv",
          ".png": "Imagen PNG (*.png)|*.png", ".xlsx": "Libro de Excel (*.xlsx)|*.xlsx",
          ".zip": "Archivos CSV en un ZIP (*.zip)|*.zip", ".json": "Archivo JSON (*.json)|*.json"}


def _shell_folder(name, fallback):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, name)[0]))
    except OSError:
        return Path(os.environ.get("USERPROFILE", str(Path.home()))) / fallback


def default(kind):
    if kind == "clips2d":
        return _shell_folder("My Video", "Videos") / "CS2 FerniPlayer"
    if kind == "clips3d":
        return folder("clips2d")
    if kind == "backups":
        return _shell_folder("Personal", "Documents") / "CS2 STATS copias"
    if kind == "exports":
        return _shell_folder("Personal", "Documents") / "CS2 STATS exportaciones"
    return _shell_folder("My Pictures", "Pictures") / "CS2 FerniPlayer"


def folder(kind):
    v = db.get_setting(KINDS[kind]["setting"])
    return Path(v) if v else default(kind)


def set_folder(kind, path):
    if path is None:
        db.ex("DELETE FROM settings WHERE key=?", (KINDS[kind]["setting"],))
    else:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        db.set_setting(KINDS[kind]["setting"], str(p))
    if kind == "clips2d":
        from . import clipenc
        clipenc.clips_dir()          # actualiza data\clips_dir.txt para el codificador de la app
    return folder(kind)


def first_time(kind):
    """¿Todavía no se ha elegido la carpeta de este tipo? Entonces se pregunta al guardar."""
    return not db.get_setting(KINDS[kind]["setting"])


def ask_enabled():
    return (db.get_setting("save_ask") or "0") == "1"


def set_ask(on):
    db.set_setting("save_ask", "1" if on else "0")


def info():
    return {"ask": ask_enabled(),
            # Sin elegir, la carpeta sale en blanco: cada usuario la decide la primera vez que guarda
            "kinds": [{"id": k, "label": v["label"], "dir": str(folder(k)) if db.get_setting(v["setting"]) else "",
                       "custom": bool(db.get_setting(v["setting"]))} for k, v in KINDS.items()]}


def _ps(script, env):
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True, timeout=900,
                       env=dict(os.environ, **env), creationflags=NO_WINDOW)
    return r.stdout.decode("utf-8", "replace").strip()


_FORM = ("Add-Type -AssemblyName System.Windows.Forms;"
         "$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true;ShowInTaskbar=$false};"
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8;")


def choose_folder(kind, first=False):
    """Selector de carpeta de Windows. None si se cancela. first: es la primera vez que se guarda."""
    cur = folder(kind)
    out = _ps(_FORM + "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
              "$d.Description=$env:CS2FP_TXT;$d.ShowNewFolderButton=$true;$d.SelectedPath=$env:CS2FP_DIR;"
              "if($d.ShowDialog($o) -eq 'OK'){$d.SelectedPath}",
              {"CS2FP_DIR": str(cur if cur.exists() else cur.parent),
               "CS2FP_TXT": t(f"Elige la carpeta donde se guardarán {KINDS[kind]['what']} de CS2 STATS "
                              "(solo se pregunta esta vez)" if first else
                              f"Carpeta donde se guardan {KINDS[kind]['what']} de CS2 STATS")})
    return set_folder(kind, out) if out else None


def save_as(kind, name):
    """«Guardar como» de Windows con la carpeta de ese tipo y el nombre propuesto. Ruta elegida o None."""
    d = folder(kind)
    d.mkdir(parents=True, exist_ok=True)
    name = safe_name(name, KINDS[kind]["ext"])
    ext = Path(name).suffix.lower()
    out = _ps(_FORM + "$d=New-Object System.Windows.Forms.SaveFileDialog;"
              "$d.Title=$env:CS2FP_TXT;$d.InitialDirectory=$env:CS2FP_DIR;$d.FileName=$env:CS2FP_NAME;"
              "$d.Filter=$env:CS2FP_FILTER;$d.DefaultExt=$env:CS2FP_EXT;$d.AddExtension=$true;$d.OverwritePrompt=$true;"
              "if($d.ShowDialog($o) -eq 'OK'){$d.FileName}",
              {"CS2FP_DIR": str(d), "CS2FP_NAME": name, "CS2FP_EXT": ext.lstrip("."),
               "CS2FP_FILTER": t(FILTER.get(ext, "Todos los archivos (*.*)|*.*")),
               "CS2FP_TXT": t(f"Guardar como · {KINDS[kind]['label']}")})
    if not out:
        return None
    p = Path(out)
    if p.suffix.lower() != ext:
        p = p.with_name(p.name + ext)
    remember(p)
    return p


def safe_name(name, exts):
    p = Path(str(name or "cs2"))
    ext = p.suffix.lower() if p.suffix.lower() in exts else exts[0]
    stem = p.stem if p.suffix.lower() in exts else p.name
    stem = "".join(c for c in stem if c.isalnum() or c in " ._-()").strip(" .")[:100] or "cs2"
    return stem + ext


def unique_path(d, name, exts):
    base = Path(safe_name(name, exts))
    p = Path(d) / base
    i = 2
    while p.exists():
        p = p.with_name(f"{base.stem} ({i}){base.suffix}")
        i += 1
    return p


# ---- Archivos guardados fuera de las carpetas (con «Guardar como»): la app solo los sirve si los guardó ella
def _known():
    try:
        return json.loads(db.get_setting("saved_files") or "[]")
    except ValueError:
        return []


def remember(p):
    k = [x for x in _known() if x != str(p)][-299:] + [str(p)]
    db.set_setting("saved_files", json.dumps(k))


def allowed(p):
    """¿Puede la app enseñar/abrir este archivo? Solo vídeos, imágenes y exportaciones suyos."""
    p = Path(p)
    if p.suffix.lower() not in VIDEO_EXT + (".png",) + EXPORT_EXT or not p.is_file():
        return False
    if str(p) in _known():
        return True
    return any(p.parent == folder(k) for k in KINDS)


def place(kind, src, dest=None):
    """Mueve un vídeo recién creado en la carpeta de su tipo a la ruta elegida en «Guardar como».
    Si el vídeo salió con otra extensión (WebM en vez de MP4), se respeta la suya."""
    src = Path(src)
    if src.parent != folder(kind) and src.parent != folder("clips2d") or not src.is_file():
        raise ValueError("Ese archivo no es un clip recién creado")
    if not dest:
        return src
    dest = Path(dest)
    if dest.suffix.lower() != src.suffix.lower():
        dest = dest.with_suffix(src.suffix)
    if dest.resolve() == src.resolve():
        return src
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()        # ya confirmaste en Windows que se sustituye
    shutil.move(str(src), str(dest))
    remember(dest)
    return dest


def reveal(p):
    p = Path(p) if p else None
    if p and allowed(p):
        subprocess.Popen(["explorer", f"/select,{p}"])


def open_folder(kind):
    d = folder(kind)
    d.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["explorer", str(d)])
