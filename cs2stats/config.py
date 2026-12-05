"""Detección local de Steam, CS2 y tus cuentas (sin internet)."""
import os
import re
import secrets
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent   # el código (app.py, cs2stats, static, tools)
# Versión instalada (la empaqueta tools\empaquetar.py): el código va en la carpeta del programa y lleva
# este archivo. Los datos de cada usuario de Windows (su base de datos, sus demos…) van aparte, en
# %LOCALAPPDATA%\CS2 STATS (datos): así cada uno empieza en blanco y desinstalar o actualizar no los borra.
INSTALLED = (ROOT / "instalada.txt").is_file()
SEED_DIR = ROOT / "seed"   # solo en la versión instalada: lineups de demos pro ya procesados


def _home():
    if os.environ.get("CS2STATS_HOME"):
        return Path(os.environ["CS2STATS_HOME"])
    if INSTALLED:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CS2 STATS (datos)"
    return ROOT


HOME = _home()
DATA_DIR = HOME / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "cs2stats.db"
UPLOAD_DIR = HOME / "demos"
UPLOAD_DIR.mkdir(exist_ok=True)
CSSTATS_DIR = HOME / "csstats"  # páginas de csstats.gg guardadas con Ctrl+S
CSSTATS_DIR.mkdir(exist_ok=True)
TOKEN_FILE = DATA_DIR / "gsi_token.txt"

HOST = "127.0.0.1"
PORT = int(os.environ.get("CS2STATS_PORT", 3030))  # CS2 envía el GSI a este puerto
CS2_APPID = "730"
GSI_CFG_NAME = "gamestate_integration_cs2stats.cfg"


def steam_path():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        p = Path(r"C:\Program Files (x86)\Steam")
        return p if p.exists() else None


def _vdf_pairs(text):
    return re.findall(r'"([^"]*)"\s+"([^"]*)"', text)


def cs2_game_dir():
    """Devuelve ...\\Counter-Strike Global Offensive\\game\\csgo o None."""
    sp = steam_path()
    if not sp:
        return None
    libs = [sp]
    lf = sp / "steamapps" / "libraryfolders.vdf"
    if lf.exists():
        text = lf.read_text(encoding="utf-8", errors="ignore")
        # Bloques por librería: path + apps
        for block in re.split(r'\n\s*"\d+"\s*\n\s*\{', text)[1:]:
            m = re.search(r'"path"\s+"([^"]+)"', block)
            if m and re.search(r'"%s"\s+"' % CS2_APPID, block):
                libs.insert(0, Path(m.group(1).replace("\\\\", "\\")))
            elif m:
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
    for lib in libs:
        d = lib / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo"
        if d.exists():
            return d
    return None


def local_steam_accounts():
    """Cuentas que han iniciado sesión en este PC: {steamid64: nombre}."""
    sp = steam_path()
    out = {}
    if not sp:
        return out
    f = sp / "config" / "loginusers.vdf"
    if not f.exists():
        return out
    text = f.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r'"(7656\d{13})"\s*\{([^}]*)\}', text):
        name = dict(_vdf_pairs(m.group(2))).get("PersonaName", m.group(1))
        out[m.group(1)] = name
    return out


def gsi_token():
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    t = secrets.token_hex(16)
    TOKEN_FILE.write_text(t)
    return t


def gsi_cfg_text():
    return f'''"CS2 Stats App"
{{
    "uri"       "http://{HOST}:{PORT}/gsi"
    "timeout"   "5.0"
    "buffer"    "0.1"
    "throttle"  "0.5"
    "heartbeat" "30.0"
    "auth"
    {{
        "token" "{gsi_token()}"
    }}
    "data"
    {{
        "provider"            "1"
        "map"                 "1"
        "round"               "1"
        "player_id"           "1"
        "player_state"        "1"
        "player_position"     "1"
        "player_weapons"      "1"
        "player_match_stats"  "1"
    }}
}}
'''


def install_gsi_cfg():
    """Escribe el .cfg de GSI en la carpeta de CS2. Devuelve (ok, mensaje)."""
    d = cs2_game_dir()
    if not d:
        return False, "No encontré la carpeta de CS2."
    target = d / "cfg" / GSI_CFG_NAME
    text = gsi_cfg_text()
    if target.exists() and target.read_text(encoding="utf-8", errors="ignore") == text:
        return True, f"GSI ya instalado en {target}"
    target.write_text(text, encoding="utf-8")
    return True, f"GSI instalado en {target} (reinicia CS2 si estaba abierto)"


def demo_folders():
    folders = [UPLOAD_DIR]
    d = cs2_game_dir()
    if d:
        for sub in ("replays", ""):
            p = d / sub if sub else d
            if p.exists():
                folders.append(p)
    return folders
