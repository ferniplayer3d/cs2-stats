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


# Steam y CS2 se buscan en cada PC (no se guarda ninguna ruta): primero donde lo apunta Steam en el registro
# de Windows y, si no, en las carpetas típicas de cada disco. El resultado se recuerda un minuto para no
# repetir la búsqueda en cada consulta.
_STEAM_KEYS = ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"))
_COMMON = (r"Program Files (x86)\Steam", r"Program Files\Steam", "Steam", "SteamLibrary", r"Games\Steam",
           r"Games\SteamLibrary", r"Juegos\Steam", r"Juegos\SteamLibrary", "Steam Library")
CS2_SUB = Path("steamapps") / "common" / "Counter-Strike Global Offensive" / "game" / "csgo"
_cache = {}


def _fixed_drives():
    """Discos fijos del PC (C:, D:…), sin unidades de red ni lectores que tarden en responder."""
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        out = []
        for i in range(26):
            if mask >> i & 1:
                d = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(d) == 3:   # DRIVE_FIXED
                    out.append(Path(d))
        return out
    except (OSError, AttributeError):
        return [Path("C:\\")]


def _remember(key, fn):
    import time
    c = _cache.get(key)
    if c and time.monotonic() - c[0] < 60 and (c[1] is None or c[1][0].exists()):
        return c[1]
    v = fn()
    _cache[key] = (time.monotonic(), v)
    return v


def _find_steam():
    for hive, key, val in _STEAM_KEYS:
        try:
            with winreg.OpenKey(hive, key) as k:
                p = Path(winreg.QueryValueEx(k, val)[0])
            if (p / "steam.exe").exists() or (p / "steamapps").exists():
                return p, "registro de Steam"
        except OSError:
            pass
    for drv in _fixed_drives():
        for sub in _COMMON:
            p = drv / sub
            if (p / "steam.exe").exists():
                return p, f"buscada en el disco {drv.drive}"
    return None


def steam_path():
    r = _remember("steam", _find_steam)
    return r[0] if r else None


def _vdf_pairs(text):
    return re.findall(r'"([^"]*)"\s+"([^"]*)"', text)


def _find_cs2():
    found = _remember("steam", _find_steam)
    libs = []
    if found:
        sp, how = found
        libs.append((sp, how))
        lf = sp / "steamapps" / "libraryfolders.vdf"
        if lf.exists():
            text = lf.read_text(encoding="utf-8", errors="ignore")
            # Bloques por librería: path + apps (la que tiene CS2, primero)
            for block in re.split(r'\n\s*"\d+"\s*\n\s*\{', text)[1:]:
                m = re.search(r'"path"\s+"([^"]+)"', block)
                if m:
                    lib = (Path(m.group(1).replace("\\\\", "\\")), "bibliotecas de Steam")
                    libs.insert(0, lib) if re.search(r'"%s"\s+"' % CS2_APPID, block) else libs.append(lib)
    for lib, how in libs:
        if (lib / CS2_SUB).exists():
            return lib / CS2_SUB, how
    # Sin Steam en el registro (otro usuario de Windows, Steam movido…): bibliotecas típicas de cada disco
    for drv in _fixed_drives():
        for sub in _COMMON:
            if (drv / sub / CS2_SUB).exists():
                return drv / sub / CS2_SUB, f"buscada en el disco {drv.drive}"
    return None


def cs2_game_dir():
    """Devuelve ...\\Counter-Strike Global Offensive\\game\\csgo o None."""
    r = _remember("cs2", _find_cs2)
    return r[0] if r else None


def cs2_detection():
    """Cómo se ha encontrado la carpeta de CS2 (para Configuración). Vuelve a buscar si se pide."""
    r = _remember("cs2", _find_cs2)
    return {"dir": str(r[0]) if r else None, "how": r[1] if r else None}


def redetect():
    _cache.clear()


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


STEAMID64_BASE = 76561197960265728   # SteamID64 = esta base + el número de cuenta de las carpetas userdata


def _steam_installs():
    """Todas las carpetas de Steam del PC: la del registro y las típicas de cada disco (otro Steam, otro
    usuario de Windows, una copia vieja…)."""
    out = []
    sp = steam_path()
    if sp:
        out.append(sp)
    for drv in _fixed_drives():
        for sub in _COMMON:
            p = drv / sub
            if (p / "config").is_dir() or (p / "userdata").is_dir():
                if not any(p.resolve() == o.resolve() for o in out):
                    out.append(p)
    return out


def search_steam_accounts():
    """Busca a fondo las cuentas de Steam usadas en este PC: {steamid64: nombre}.

    Lee el loginusers.vdf de cada Steam que encuentre y además las carpetas userdata (quedan aunque
    Steam haya olvidado la cuenta en la pantalla de inicio de sesión); el nombre sale de su localconfig."""
    out = {}
    for sp in _steam_installs():
        f = sp / "config" / "loginusers.vdf"
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"(7656\d{13})"\s*\{([^}]*)\}', text):
                out.setdefault(m.group(1), dict(_vdf_pairs(m.group(2))).get("PersonaName") or m.group(1))
        ud = sp / "userdata"
        if ud.is_dir():
            for d in ud.iterdir():
                if not (d.is_dir() and d.name.isdigit() and int(d.name) > 0):
                    continue
                sid = str(STEAMID64_BASE + int(d.name))
                name = None
                lc = d / "config" / "localconfig.vdf"
                if lc.is_file():
                    try:
                        m = re.search(r'"PersonaName"\s+"([^"]*)"', lc.read_text(encoding="utf-8", errors="ignore"))
                        name = m.group(1) if m else None
                    except OSError:
                        pass
                if name or (d / "730").is_dir():   # sin nombre, solo si ha jugado a CS2 (AppID 730)
                    if not out.get(sid) or out[sid] == sid:
                        out[sid] = name or sid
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
