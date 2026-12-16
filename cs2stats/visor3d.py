"""Visor 3D de skins: el arma de CS2 en 3D con su skin, el float (desgaste) y el patrón (seed).

Todo sale de tu propia instalación de CS2, en solo lectura (como los radares), y se guarda en la carpeta
de datos: nada de esto va en el código de la app ni en GitHub.

- Modelo y texturas: Source 2 Viewer CLI (de código abierto, se descarga desde la app con tu permiso)
  los exporta a glTF y PNG.
- Shader: las skins de CS2 se pintan con un shader de Valve («csgo_customweapon») que mezcla el dibujo,
  el desgaste y la suciedad. El CLI lo descompila del propio juego (el mismo que usa CS2) y aquí se traduce
  a WebGL para que el navegador lo ejecute igual. Así el float y el patrón salen como en el juego.
- Lo que no está en los archivos (cómo coloca CS2 el dibujo con el seed) se calcula en visor3d.js con el
  mismo generador de números aleatorios de Source.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .config import DATA_DIR, cs2_game_dir

CACHE = DATA_DIR / "visor3d"
CAT_VERSION = 5                  # solo el catalogo (nombres y lista de skins): va en el nombre de su cache
VERSION = 9                      # súbelo si cambia el formato de lo preparado (se rehace todo)
SKIN_VERSION = 6                 # solo las skins preparadas (manifest): súbelo si cambia cómo se monta una skin
CLI_VERSION = "21.2"
CLI_URL = (f"https://github.com/ValveResourceFormat/ValveResourceFormat/releases/download/{CLI_VERSION}/"
           "cli-windows-x64.zip")
CLI_SHA256 = "baf2c34a5d6a7b8424a9f67444823871bdf585f3a3be8d1bd1c2e92974da41ba"
CLI_SIZE_MB = 68
TOOLS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CS2 STATS (datos)" / "herramientas"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# Texturas que el shader lee como color (sRGB); el resto son datos (máscaras, desgaste, posición…)
SRGB = {"g_tColor", "g_tPattern", "g_tGrunge"}
WEAR_NAMES = [(0.07, "Recién fabricado", "Factory New"), (0.15, "Casi nuevo", "Minimal Wear"),
              (0.38, "Algo desgastado", "Field-Tested"), (0.45, "Bastante desgastado", "Well-Worn"),
              (1.01, "Deplorable", "Battle-Scarred")]
RARITY = {"common": "#b0c3d9", "uncommon": "#5e98d9", "rare": "#4b69ff", "mythical": "#8847ff",
          "legendary": "#d32ce6", "ancient": "#eb4b4b", "immortal": "#e4ae39", "unusual": "#ffd700"}

_lock = threading.Lock()
_jobs = {}            # clave -> {"state": "running|done|error", "step", "error", "t"}
_tex_lock = threading.Lock()
_tex_locks = {}
_dl = {"state": None, "pct": 0, "error": None}


# ------------------------------------------------------------------ herramienta (Source 2 Viewer CLI)

def cli_path():
    for base in (TOOLS,):
        for d in sorted(base.glob("source2viewer-cli-*"), reverse=True) if base.exists() else []:
            exe = d / "Source2Viewer-CLI.exe"
            if exe.exists():
                return exe
    return None


PARTS = 4            # trozos en paralelo: GitHub a veces da conexiones lentísimas y otras rápidas
STALL_S = 15         # sin recibir nada en este tiempo, el trozo se reconecta desde donde iba


def _download(url, path):
    """Descarga en trozos (cabecera Range) en paralelo; cada trozo se reanuda solo si se corta o se para.
    Si el servidor no admite trozos, la baja de una vez (también reanudando)."""
    ua = {"User-Agent": "CS2-STATS"}
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD", headers=ua), timeout=30) as r:
        total = int(r.headers.get("Content-Length") or 0)
        ranges = "bytes" in (r.headers.get("Accept-Ranges") or "")
    if not total:
        raise RuntimeError("GitHub no dice el tamaño de la descarga")
    with open(path, "wb") as f:
        f.truncate(total)
    n = PARTS if ranges else 1
    step = -(-total // n)
    parts = [[i * step, min(total, (i + 1) * step) - 1] for i in range(n)]
    done = [0] * n
    errors = []
    _dl.update(total_mb=round(total / 1048576, 1))

    def part(i):
        start, end = parts[i]
        pos, fails = start, 0
        while pos <= end:
            try:
                hdr = dict(ua, Range=f"bytes={pos}-{end}") if ranges else ua
                with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=STALL_S) as r, \
                        open(path, "r+b") as f:
                    if ranges and r.status != 206:
                        raise RuntimeError("el servidor no respetó el trozo pedido")
                    f.seek(pos)
                    while pos <= end:
                        b = r.read(1 << 16)
                        if not b:
                            break
                        f.write(b)
                        pos += len(b)
                        done[i] = pos - start
                        fails = 0
                if pos <= end:
                    raise RuntimeError("la descarga se cortó")
            except Exception as e:       # se corta o se queda parada: se vuelve a pedir desde donde iba
                fails += 1
                if fails > 8 or (not ranges and pos > start):
                    errors.append(str(e))
                    return
                time.sleep(min(10, fails * 1.5))

    th = [threading.Thread(target=part, args=(i,), daemon=True) for i in range(n)]
    for t in th:
        t.start()
    last, t0 = 0, time.time()
    while any(t.is_alive() for t in th):
        time.sleep(.5)
        got = sum(done)
        now = time.time()
        _dl.update(pct=min(99, int(100 * got / total)), mb=round(got / 1048576, 1),
                   kbps=round((got - last) / 1024 / max(.1, now - t0)))
        last, t0 = got, now
    if errors or sum(done) < total:
        raise RuntimeError("No se pudo completar la descarga (" + (errors[0] if errors else "incompleta") +
                           "). Vuelve a intentarlo.")


def download_cli():
    """Descarga el CLI (la pide el usuario con un botón). Comprueba el SHA-256 antes de descomprimir."""
    if _dl["state"] == "running":
        return
    _dl.update(state="running", pct=0, mb=0, kbps=0, step="download", error=None)

    def run():
        tmp = TOOLS / "_descarga"
        try:
            TOOLS.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
            zpath = tmp / "cli.zip"
            _download(CLI_URL, zpath)
            h = hashlib.sha256()
            with open(zpath, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            if h.hexdigest() != CLI_SHA256:
                raise RuntimeError("La descarga no coincide con la oficial (SHA-256 distinto); no se instala.")
            _dl["step"] = "unzip"
            dest = TOOLS / f"source2viewer-cli-{CLI_VERSION}"
            shutil.rmtree(dest, ignore_errors=True)
            with zipfile.ZipFile(zpath) as z:
                for n in z.namelist():   # sin rutas raras dentro del zip
                    if n.startswith(("/", "\\")) or ".." in n:
                        raise RuntimeError("Zip con rutas no válidas")
                z.extractall(dest)
            _dl.update(state="done", pct=100)
        except Exception as e:
            _dl.update(state="error", error=str(e))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    threading.Thread(target=run, name="visor3d-cli", daemon=True).start()


def _vpk_path():
    d = cs2_game_dir()
    return (d / "pak01_dir.vpk") if d else None


def _cli(args, timeout=600):
    exe = cli_path()
    if not exe:
        raise RuntimeError("Falta Source 2 Viewer CLI")
    p = subprocess.run([str(exe)] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "error del CLI").strip()[-600:])
    return p.stdout


# Lo que se lee del VPK (materiales, .vcompmat, shaders) no cambia hasta que se actualiza CS2: cada llamada al
# CLI se guarda en disco y en memoria con la fecha del VPK. Cada llamada cuesta ~0,5 s solo en arrancar el CLI y
# leer el índice del VPK, y el material del arma, sus entradas y los .vcompmat comunes son los mismos en todas
# sus skins. Si dos hilos piden lo mismo a la vez, el segundo espera al primero en vez de repetir la llamada.
_cli_mem = {}
_cli_busy = {}
_cli_lock = threading.Lock()


def _cli_cached(args, timeout=600):
    key = hashlib.sha1("\0".join([*args, _vpk_stamp(), str(VERSION)]).encode()).hexdigest()
    with _cli_lock:
        if key in _cli_mem:
            return _cli_mem[key]
        ev = _cli_busy.get(key)
        owner = ev is None
        if owner:
            ev = _cli_busy[key] = threading.Event()
    if not owner:
        ev.wait(timeout)
        with _cli_lock:
            if key in _cli_mem:
                return _cli_mem[key]
        return _cli_cached(args, timeout)      # el otro falló: se intenta aquí (y se ve su error)
    try:
        f = CACHE / "cli" / f"{key}.txt"
        try:
            txt = f.read_text(encoding="utf-8")
        except OSError:
            txt = _cli(args, timeout)
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_text(txt, encoding="utf-8")
            tmp.replace(f)
        with _cli_lock:
            _cli_mem[key] = txt
            while len(_cli_mem) > 96:
                _cli_mem.pop(next(iter(_cli_mem)))
        return txt
    finally:
        with _cli_lock:
            _cli_busy.pop(key, None)
        ev.set()


# Llamadas que se adelantan en paralelo (sus resultados quedan en la caché de arriba)
from concurrent.futures import ThreadPoolExecutor   # noqa: E402
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="visor3d-cli")


def _warm(fn, *a):
    def run():
        try:
            fn(*a)
        except Exception:       # solo era adelantar trabajo: el paso de verdad dará el error si lo hay
            pass
    return _pool.submit(run)


def _vpk_stamp():
    v = _vpk_path()
    try:
        return f"{int(v.stat().st_mtime)}" if v else "0"
    except OSError:
        return "0"


def status():
    v = _vpk_path()
    return {"cli": bool(cli_path()), "cli_version": CLI_VERSION, "cli_size_mb": CLI_SIZE_MB,
            "cs2": bool(v and v.exists()), "download": dict(_dl)}


# ------------------------------------------------------------------ KeyValues (KV1 de items_game y KV3 del CLI)

def _kv1(text):
    """items_game.txt / csgo_*.txt -> dict anidado (claves repetidas: la última gana, salvo listas que no usamos)."""
    tok = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|//[^\n]*')
    root, stack, key = {}, [], None
    cur = root
    for m in tok.finditer(text):
        s, br = m.group(1), m.group(2)
        if br == "{":
            new = {}
            if key is not None:
                if isinstance(cur.get(key), dict):
                    new = cur[key]          # bloques repetidos (p. ej. varios "items"): se juntan
                cur[key] = new
            stack.append(cur)
            cur, key = new, None
        elif br == "}":
            cur = stack.pop() if stack else root
            key = None
        elif s is not None:
            if key is None:
                key = s
            else:
                cur[key] = s
                key = None
    return root


def _kv3(text):
    """Texto KV3 que imprime el CLI -> objetos de Python."""
    c = text.find("-->")
    i = text.find("{", c + 3 if c >= 0 else 0)
    s = text[i:]
    tok = re.compile(r'\s*(?:(\{)|(\})|(\[)|(\])|(=)|(,)|(?:\w+:)?"((?:[^"\\]|\\.)*)"|([^\s=,\[\]{}]+))')
    toks = []
    pos = 0
    while pos < len(s):
        m = tok.match(s, pos)
        if not m or m.end() == pos:
            pos += 1
            continue
        pos = m.end()
        if m.group(1): toks.append("{")
        elif m.group(2): toks.append("}")
        elif m.group(3): toks.append("[")
        elif m.group(4): toks.append("]")
        elif m.group(5): toks.append("=")
        elif m.group(6): continue
        elif m.group(7) is not None: toks.append(("s", m.group(7)))
        elif m.group(8) is not None: toks.append(("w", m.group(8)))
    it = iter(range(len(toks)))
    k = [0]

    def val():
        t = toks[k[0]]
        k[0] += 1
        if t == "{":
            d = {}
            while toks[k[0]] != "}":
                name = toks[k[0]][1]
                k[0] += 2                   # nombre y "="
                d[name] = val()
            k[0] += 1
            return d
        if t == "[":
            a = []
            while toks[k[0]] != "]":
                a.append(val())
            k[0] += 1
            return a
        kind, v = t
        if kind == "s":
            return v
        if v in ("true", "false"):
            return v == "true"
        try:
            return float(v) if any(c in v for c in ".eE") else int(v)
        except ValueError:
            return v
    del it
    try:
        return val()
    except (IndexError, TypeError):
        return {}


def _data_block(path):
    """Bloque DATA (KV3) de un recurso compilado del VPK."""
    out = _cli_cached(["-i", str(_vpk_path()), "-f", path, "-b", "DATA"])
    return _kv3(out[out.find("<!-- kv3"):] if "<!-- kv3" in out else out)


def _mat_params(path):
    """Parámetros de un .vmat_c: {"int": {}, "float": {}, "vector": {}, "texture": {}, "string": {}}."""
    d = _data_block(path if path.endswith("_c") else path + "_c")
    out = {"shader": d.get("m_shaderName"), "int": {}, "float": {}, "vector": {}, "texture": {}, "string": {}}
    for key, kind, field in (("m_intParams", "int", "m_nValue"), ("m_floatParams", "float", "m_flValue"),
                             ("m_vectorParams", "vector", "m_value"), ("m_textureParams", "texture", "m_pValue"),
                             ("m_stringAttributes", "string", "m_value"), ("m_intAttributes", "int", "m_nValue"),
                             ("m_floatAttributes", "float", "m_flValue")):
        for p in d.get(key) or []:
            if isinstance(p, dict) and "m_name" in p:
                out[kind][p["m_name"]] = p.get(field)
    return out


# ------------------------------------------------------------------ catálogo de armas y skins

def _read_vpk(path):
    import vpk
    return vpk.open(str(_vpk_path())).get_file(path).read()


_GEMS = {"ruby": ("Rubí", "Ruby"), "sapphire": ("Zafiro", "Sapphire"), "blackpearl": ("Perla negra", "Black Pearl"),
         "emerald": ("Esmeralda", "Emerald")}


def _variant(kit, lang, collection=None):
    """Etiqueta corta para distinguir paint kits que comparten nombre."""
    en = lang == "en"
    m = re.search(r"phase(\d)", kit)
    if m:
        return ("Phase " if en else "Fase ") + m.group(1)
    for k, (es_, en_) in _GEMS.items():
        if k in kit:
            return en_ if en else es_
    return collection or ""


def catalog(lang="es"):
    """Armas con sus skins (las que CS2 tiene de verdad para cada arma, por sus iconos generados)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"catalogo{CAT_VERSION}-{lang}.json"
    stamp = _vpk_stamp()
    if f.exists():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp and c.get("v") == VERSION:
                return c
        except ValueError:
            pass
    import vpk
    pak = vpk.open(str(_vpk_path()))
    ig = _kv1(pak.get_file("scripts/items/items_game.txt").read().decode("utf-8", "replace"))["items_game"]
    loc, loc_en = {}, {}
    for name in (f"resource/csgo_{'english' if lang == 'en' else 'spanish'}.txt", "resource/csgo_english.txt"):
        try:
            raw = pak.get_file(name).read()
        except Exception:
            continue
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
        for k, v in _loc_pairs(text):
            loc.setdefault(k.lower(), v)
            if name.endswith("english.txt"):
                loc_en.setdefault(k.lower(), v)

    def tr(tag):
        return loc.get((tag or "").lstrip("#").lower()) or ""

    def game_name(tag, fallback):
        """Nombre del arma como sale en el juego: el original en ingles, que CS2 usa para casi todas
        (Paracord, Karambit, Desert Eagle...), sin la palabra Knife."""
        n = loc_en.get((tag or "").lstrip("#").lower()) or tr(tag) or fallback
        return re.sub(r"\s+Knife$", "", n)

    prefabs = ig.get("prefabs") or {}

    def resolve(d, depth=0):
        """Campos de un item siguiendo su cadena de prefabs."""
        out = {}
        for p in (d.get("prefab") or "").split():
            if p in prefabs and depth < 8:
                out.update(resolve(prefabs[p], depth + 1))
        out.update({k: v for k, v in d.items() if not isinstance(v, dict) or k in ("visuals",)})
        return out

    weapons = {}
    for idx, it in (ig.get("items") or {}).items():
        if not isinstance(it, dict):
            continue
        r = resolve(it)
        cls = it.get("name") or ""
        model = r.get("model_player") or ""
        if cls.startswith("weapon_") and "weapons/models/" in model:
            weapons[cls[7:]] = {"id": cls[7:], "name": game_name(r.get("item_name"), cls[7:]), "model": model,
                                "knife": "knife" in cls or "bayonet" in cls, "icon": cls, "def": int(idx)}
        elif "hands_paintable" in (it.get("prefab") or "") and "/arms/glove_" in model:
            weapons[cls] = {"id": cls, "name": game_name(r.get("item_name"), cls), "model": model,
                            "knife": False, "glove": True, "icon": cls, "def": int(idx)}
    kits = {}
    for idx, k in (ig.get("paint_kits") or {}).items():
        if isinstance(k, dict) and k.get("name") and k["name"] != "default":
            kits[k["name"]] = {"id": int(idx), "name": k["name"], "tag": tr(k.get("description_tag")) or k["name"],
                               "style": int(k.get("style") or 0), "legacy": k.get("use_legacy_model") == "1",
                               "wmin": float(k.get("wear_remap_min") or 0), "wmax": float(k.get("wear_remap_max") or 1),
                               "comp": k.get("composite_material_path"),
                               "family": k.get("same_name_family_aggregate")}
    rarity = {}
    for k, v in (ig.get("paint_kits_rarity") or {}).items():
        rarity[k] = RARITY.get(v)
    # Parejas arma+skin por los iconos que genera CS2:
    # panorama/images/econ/default_generated/<weapon_arma | guantes>_<skin>_light_png.vtex_c
    # (los iconos de skins retiradas, sin paint kit ni material, se quedan fuera: no se pueden pintar)
    pairs = {}
    by_icon = sorted(((wd["icon"], w) for w, wd in weapons.items()), key=lambda x: len(x[0]), reverse=True)
    lower = {k.lower(): k for k in kits}
    pre = "panorama/images/econ/default_generated/"
    for n in pak:
        if not n.startswith(pre) or not n.endswith("_light_png.vtex_c"):
            continue
        rest = n[len(pre):-len("_light_png.vtex_c")]
        w = next((w for ic, w in by_icon if rest.startswith(ic + "_")), None)
        if not w:
            continue
        kit = lower.get(rest[len(weapons[w]["icon"]) + 1:].lower())
        if not kit:
            continue
        pairs.setdefault(w, {})[kit] = n[:-2]          # icono (vtex sin «_c»): la vista previa del buscador
    # Coleccion de cada arma+skin, para distinguir skins distintas que se llaman igual (MAG-7 Capa de herrumbre)
    coll = {}
    for sd in (ig.get("item_sets") or {}).values():
        if isinstance(sd, dict) and isinstance(sd.get("items"), dict):
            for key in sd["items"]:
                coll.setdefault(key, tr(sd.get("name")))
    out_w = []
    for w, ks in pairs.items():
        wd = weapons[w]
        # El juego tiene dos versiones de algunos acabados de cuchillo: la antigua y la rehecha para CS2
        # (aq_oiled y aq_oiled_knife) y las trata como la misma skin. Se deja una: en los cuchillos la nueva,
        # en el resto la original. (Las fases de Doppler también comparten familia, pero son skins distintas.)
        for k in [k for k in ks if k.endswith("_knife") and k[:-6] in ks]:
            ks.pop(k[:-6] if wd["knife"] else k, None)
        lst = sorted(({"kit": k, "name": kits[k]["tag"], "color": rarity.get(k), "wmin": kits[k]["wmin"],
                       "wmax": kits[k]["wmax"], "img": ic} for k, ic in ks.items()), key=lambda x: x["name"].lower())
        count = {}
        for s in lst:
            count[s["name"]] = count.get(s["name"], 0) + 1
        for s in lst:                       # mismos nombres (fases de Doppler, versión de cuchillo...)
            if count[s["name"]] > 1:
                s["variant"] = _variant(s["kit"], lang, coll.get(f"[{s['kit']}]{wd['icon']}"))
        lst.sort(key=lambda x: (x["name"].lower(), x.get("variant", "")))
        out_w.append({**wd, "skins": lst})
    out_w.sort(key=lambda x: (bool(x.get("glove")), x["knife"], x["name"].lower()))
    c = {"v": VERSION, "stamp": stamp, "weapons": out_w, "kits": kits}
    f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    return c


# ------------------------------------------------------------------ traducción del shader a WebGL2 (GLSL ES 3.00)

GLES_PRELUDE = """#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
#define SPIRV_CROSS_FLATTEN
#define SPIRV_CROSS_BRANCH
#define SPIRV_CROSS_UNROLL
#define SPIRV_CROSS_LOOP
float saturate(float x) { return clamp(x, 0.0, 1.0); }
vec2 saturate(vec2 x) { return clamp(x, 0.0, 1.0); }
vec3 saturate(vec3 x) { return clamp(x, 0.0, 1.0); }
vec4 saturate(vec4 x) { return clamp(x, 0.0, 1.0); }
float cs2_x(float a) { return a; }
float cs2_x(vec2 a) { return a.x; }
float cs2_x(vec3 a) { return a.x; }
float cs2_x(vec4 a) { return a.x; }
"""
_T = {"float2": "vec2", "float3": "vec3", "float4": "vec4", "int2": "ivec2", "int3": "ivec3", "int4": "ivec4",
      "uint2": "uvec2", "uint3": "uvec3", "uint4": "uvec4", "bool2": "bvec2", "bool3": "bvec3", "bool4": "bvec4",
      "float2x2": "mat2", "float3x3": "mat3", "float4x4": "mat4", "lerp": "mix", "frac": "fract",
      "rsqrt": "inversesqrt", "atan2": "atan", "ddx": "dFdx", "ddy": "dFdy", "fmod": "mod"}


def _splat_swizzles(code):
    """`expr.xxx` (repetir .x) -> vec3(cs2_x(expr)): en GLSL no se puede hacer swizzle a un float."""
    out, i = [], 0
    pat = re.compile(r"\.(x{2,4})\b")
    while True:
        m = pat.search(code, i)
        if not m:
            out.append(code[i:])
            break
        start = m.start()
        j = start - 1
        if j >= 0 and code[j] == ")":
            depth = 0
            while j >= 0:
                if code[j] == ")":
                    depth += 1
                elif code[j] == "(":
                    depth -= 1
                    if depth == 0:
                        break
                j -= 1
            while j > 0 and (code[j - 1].isalnum() or code[j - 1] == "_"):
                j -= 1
        else:
            while j >= 0 and (code[j].isalnum() or code[j] in "_."):
                j -= 1
            j += 1
        expr = code[j:start]
        n = len(m.group(1))
        out.append(code[i:j])
        out.append(f"vec{n}(cs2_x({expr}))")
        i = m.end()
    return "".join(out)


def _hlsl_to_glsl(src):
    """La salida HLSL de SPIRV-Cross (solo el subconjunto que usa) -> el mismo formato que la de GLSL."""
    uniforms, textures, samplers, inputs = [], [], {}, []
    s = src
    cb = re.search(r"cbuffer\s+\w+\s*:[^{]*\{(.*?)\};", s, re.S)
    if cb:
        s = s[:cb.start()] + s[cb.end():]
        for t, n in re.findall(r"^\s*(\w+)\s+(\w+)\s*:\s*packoffset", cb.group(1), re.M):
            short = re.sub(r"^_\w+?_\d+_", "", n)
            uniforms.append((_T.get(t, t), short))
            s = re.sub(r"\b%s\b" % n, short, s)
    for n in re.findall(r"Texture2D(?:<\w+>)?\s+(\w+)\s*:\s*register\([^)]*\);", s):
        textures.append(n)
    s = re.sub(r"Texture2D(?:<\w+>)?\s+\w+\s*:\s*register\([^)]*\);\n?", "", s)
    s = re.sub(r"SamplerState\s+\w+\s*:\s*register\([^)]*\);\n?", "", s)
    for t, n, k in re.findall(r"(\w+)\s+(input_\d+)\s*:\s*TEXCOORD(\d+);", s):
        inputs.append((_T.get(t, t), n, int(k)))
    s = re.sub(r"struct\s+PS_(?:INPUT|OUTPUT)\s*\{.*?\};\n?", "", s, flags=re.S)
    s = re.sub(r"PS_OUTPUT\s+MainPs\s*\(.*", "", s, flags=re.S)       # la función de entrada va al final
    s = re.sub(r"static\s+\w+\s+(input_\d+|output_\d+);\n?", "", s)
    s = re.sub(r"\bstatic\s+const\b", "const", s)
    s = re.sub(r"\bstatic\s+", "", s)

    def sample(m):
        samplers[m.group(1)] = m.group(2)
        return f"texture({m.group(1)}, "
    s = re.sub(r"(\w+)\.Sample\((\w+),\s*", sample, s)
    s = re.sub(r"(\w+)\.SampleLevel\((\w+),\s*", lambda m: (samplers.__setitem__(m.group(1), m.group(2)) or
                                                          f"textureLod({m.group(1)}, "), s)
    s = re.sub(r"(\d+\.\d*(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+)f\b", r"\1", s)
    s = re.sub(r"\b(" + "|".join(sorted(_T, key=len, reverse=True)) + r")\b", lambda m: _T[m.group(1)], s)
    s = s.replace("MainPs_inner", "cs2_main")
    s = re.sub(r"//.*", "", s)
    return {"uniforms": uniforms, "textures": textures, "samplers": samplers, "inputs": inputs,
            "outputs": [("vec4", "output_0", 0)], "body": s.strip()}


def _glsl_parse(src):
    s = src[src.find("#version"):]
    s = re.sub(r"#version.*\n", "", s)
    s = re.sub(r"#if defined\(GL_EXT_control_flow_attributes\).*?#endif\n", "", s, flags=re.S)
    uniforms, textures, samplers, inputs, outputs = [], [], {}, [], []
    for sm in re.finditer(r"layout\([^)]*\)\s*uniform\s+(\w+)\s+(\w+);\n?", s):
        st, inst = sm.group(1), sm.group(2)
        body = re.search(r"struct\s+%s\s*\{(.*?)\};\n?" % st, s, re.S)
        if not body:
            continue
        pre = "" if inst == "_Globals_" else inst + "_"
        for t, n, arr in re.findall(r"^\s*(\w+)\s+(\w+)(\[\d+\])?;", body.group(1), re.M):
            uniforms.append((t, pre + n + (arr or "")))
        s = s.replace(body.group(0), "")
        s = s.replace(sm.group(0), "")
        s = s.replace(inst + ".", pre)
    for n in re.findall(r"layout\([^)]*\)\s*uniform\s+texture2D\s+(\w+);", s):
        textures.append(n)
    s = re.sub(r"layout\([^)]*\)\s*uniform\s+texture2D\s+(\w+);", r"uniform sampler2D \1;", s)
    s = re.sub(r"layout\([^)]*\)\s*uniform\s+sampler\s+\w+;\n?", "", s)

    def samp(m):
        samplers[m.group(1)] = m.group(2)
        return m.group(1)
    s = re.sub(r"sampler2D\((\w+),\s*(\w+)\)", samp, s)
    for loc, t, n in re.findall(r"layout\(location\s*=\s*(\d+)\)\s*in\s+(\w+)\s+(\w+);", s):
        inputs.append((t, n, int(loc)))
    for loc, t, n in re.findall(r"layout\(location\s*=\s*(\d+)\)\s*out\s+(\w+)\s+(\w+);", s):
        outputs.append((t, n, int(loc)))
    s = re.sub(r"layout\(location\s*=\s*\d+\)\s*(in|out)\s+\w+\s+\w+;\n?", "", s)
    s = re.sub(r"\bvoid\s+main\s*\(", "void cs2_main(", s)
    s = re.sub(r"\[\[\w+\]\]", "", s)
    return {"uniforms": uniforms, "textures": textures, "samplers": samplers, "inputs": inputs,
            "outputs": outputs, "body": s.strip()}


def _gles_fixes(code):
    """Lo de GLSL 4.60 que WebGL 2 no tiene."""
    code = re.sub(r"^\s*#extension[^\n]*\n", "", code, flags=re.M)
    code = re.sub(r"\b(dFd[xy])(?:Fine|Coarse)\b", r"\1", code)
    code = re.sub(r"\bfwidth(?:Fine|Coarse)\b", "fwidth", code)
    # Arrays de dos dimensiones (int a[8][9]) -> una dimensión (int a[72]) con a[i * 9 + j]
    for t, n, d1, d2 in re.findall(r"\b(\w+)\s+(\w+)\[(\d+)\]\[(\d+)\]\s*;", code):
        code = re.sub(r"\b%s\s+%s\[%s\]\[%s\]" % (t, n, d1, d2), f"{t} {n}[{int(d1) * int(d2)}]", code)
        code = re.sub(r"\b%s\[([^\[\]]+)\]\[([^\[\]]+)\]" % n, lambda m, k=d2: f"{n}[({m.group(1)}) * {k} + ({m.group(2)})]", code)
    return code


def translate_ps(src):
    """Pixel shader descompilado -> {"frag": GLSL ES 3.00, uniforms, textures, samplers, inputs}."""
    p = _glsl_parse(src) if "#version" in src else _hlsl_to_glsl(src)
    body = _gles_fixes(_splat_swizzles(p["body"]))
    decl = []
    for t, n in p["uniforms"]:
        decl.append(f"uniform {t} {n};")
    if "#version" not in src:
        decl += [f"uniform sampler2D {n};" for n in p["textures"]]
    decl += [f"in {t} {n};" for t, n, _ in p["inputs"]]
    decl += [f"layout(location = {loc}) out {t} {n};" for t, n, loc in p["outputs"]]
    tail = """
uniform int cs2_post;      // 1: el destino de CS2 es sRGB y aquí no -> se deshace la conversión
uniform ivec2 cs2_ch;      // post 4: qué canales van a G (rugosidad) y B (metal)
vec3 cs2_to_linear(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c)); }
vec3 cs2_to_srgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c)); }
void main() {
    cs2_main();
    if (cs2_post == 1) output_0.rgb = cs2_to_srgb(output_0.rgb);
    if (cs2_post == 2) output_0 = vec4(1.0, cs2_to_srgb(output_0.rgb).xy, 1.0).xyzw;
    if (cs2_post == 3) output_0.rgb = cs2_to_linear(clamp(output_0.rgb, 0.0, 1.0));   // CS2 compone en gamma; el material lo decodifica
    if (cs2_post == 4) { vec3 s = cs2_to_srgb(output_0.rgb); output_0 = vec4(1.0, s[cs2_ch.x], s[cs2_ch.y], 1.0); }
    if (cs2_post == 5) {   // normal octaédrica (guantes) -> normal de espacio tangente corriente
        vec2 e = cs2_to_srgb(output_0.rgb).xy * 2.0 - 1.0;
        vec2 xy = vec2(e.x + e.y, e.x - e.y) * 0.5;
        vec3 n = normalize(vec3(xy.x, -xy.y, max(0.0, 1.0 - abs(xy.x) - abs(xy.y))));
        output_0 = vec4(n * 0.5 + 0.5, 1.0);
    }
}
"""
    frag = GLES_PRELUDE + "\n".join(decl) + "\n" + body + "\n" + tail
    return {"frag": frag, "uniforms": [{"type": t, "name": n} for t, n in p["uniforms"]],
            "textures": p["textures"], "samplers": p["samplers"],
            "inputs": [{"type": t, "name": n, "loc": l} for t, n, l in p["inputs"]]}


def translate_vs(src):
    """Vertex shader descompilado (GLSL) -> GLSL ES 3.00 que pinta la textura entera: cada vértice va a su UV
    (con g_vViewport = (0, 0, 1, 1)). Sus salidas output_N son las input_N del pixel shader. None si es HLSL."""
    if "#version" not in src:
        return None
    p = _glsl_parse(src)
    body = re.sub(r"\boutput_(\d+)\b", r"input_\1", _gles_fixes(_splat_swizzles(p["body"])))
    decl = [f"uniform {t} {n};" for t, n in p["uniforms"]]
    decl += [f"{t} {n};" for t, n, _ in p["inputs"]]            # las entradas de CS2 se rellenan en main()
    decl += [f"out {t} {n.replace('output_', 'input_')};" for t, n, _ in p["outputs"]]
    fill = []
    for t, n, _ in p["inputs"]:
        if n == "vPositionSs" or t == "vec2":
            fill.append(f"{n} = uv;")
        else:
            fill.append(f"{n} = {t}(1.0);")
    tail = "\nin vec2 uv;\nvoid main() {\n    " + "\n    ".join(fill) + \
        "\n    cs2_main();\n    gl_Position.z = 0.0;\n}\n"
    return {"vert": GLES_PRELUDE + "\n".join(decl) + "\n" + body + tail,
            "uniforms": [{"type": t, "name": n} for t, n in p["uniforms"]]}


# ------------------------------------------------------------------ preparar un arma + skin

def _safe(s):
    return re.sub(r"[^a-z0-9_]+", "_", s.lower())


def _murmur2(data, seed=0x31415926):
    """MurmurHash2 de Source 2: así nombran las expresiones del shader a los parámetros (en minúsculas)."""
    m, h, i, n = 0x5bd1e995, (seed ^ len(data)) & 0xffffffff, 0, len(data)
    while n >= 4:
        k = int.from_bytes(data[i:i + 4], "little")
        k = (k * m) & 0xffffffff
        k ^= k >> 24
        k = (k * m) & 0xffffffff
        h = ((h * m) & 0xffffffff) ^ k
        i += 4
        n -= 4
    if n == 3:
        h ^= data[i + 2] << 16
    if n >= 2:
        h ^= data[i + 1] << 8
    if n >= 1:
        h ^= data[i]
        h = (h * m) & 0xffffffff
    h ^= h >> 13
    h = (h * m) & 0xffffffff
    return h ^ (h >> 15)


def _shader_info(shader="csgo_customweapon"):
    """Parámetros del shader (valores por defecto y expresiones compiladas: p. ej. cómo coloca el patrón
    con la escala, la rotación y el desplazamiento). Se lee una vez por versión de CS2."""
    d = cs2_game_dir()
    sv = d / "shaders_vulkan_dir.vpk"
    stamp = f"{int(sv.stat().st_mtime)}" if sv.exists() else "0"
    f = CACHE / f"shader-{shader}.json"
    if f.exists():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp and c.get("v") == VERSION:
                return c
        except ValueError:
            pass
    params, srgb = {}, {}
    for stage in ("vs", "ps"):
        txt = _cli(["-i", str(sv), "-f", f"shaders/vfx/{shader}_vulkan_50_{stage}.vcs", "-a"], timeout=900)
        # Espacio de color de cada textura: su procesador de canales dice cómo está guardada (1 = sRGB)
        head, _, rest = txt.partition("m_textureChannelProcessorArray")
        procs = [int(x) for x in re.findall(r"m_outputColorSpace = (\d+)", rest.split("m_vsInputSignatureArray", 1)[0])]
        for blk in re.split(r'\n\s*m_szName = ', head)[1:]:
            nm = re.match(r'"([^"]+)"', blk)
            if not nm:
                continue
            name = nm.group(1)
            e = params.setdefault(name, {})
            fd = re.search(r"m_flDefault = \[([^\]]*)\]", blk)
            idf = re.search(r"m_intDefault = \[([^\]]*)\]", blk)
            ex = re.search(r"m_pCompiledExpression = \s*#\[([0-9A-Fa-f\s]+)\]", blk)
            if fd:
                e["f"] = [float(x) for x in fd.group(1).split(",")]
            if idf:
                e["i"] = [int(x) for x in idf.group(1).split(",")]
            ci = re.search(r"m_nChannelInfoIndex = \[\s*(-?\d+)", blk)
            if ci and stage == "ps" and 0 <= int(ci.group(1)) < len(procs):
                srgb[name] = procs[int(ci.group(1))] == 1
            if ex and ex.group(1).strip():   # la misma variable puede tener otra expresión en cada etapa
                e["expr_vs" if stage == "vs" else "expr"] = "".join(ex.group(1).split())
    # Features (F_*) en orden: las expresiones las leen por su posición
    ft = _cli(["-i", str(sv), "-f", f"shaders/vfx/{shader}_vulkan_50_features.vcs", "-a"], timeout=300)
    blk = ft.split("m_staticComboArray", 1)[1].split("m_staticComboRuleArray", 1)[0] if "m_staticComboArray" in ft else ""
    features = re.findall(r'm_szName = "([^"]+)"', blk)
    c = {"v": VERSION, "stamp": stamp, "params": params, "features": features, "srgb": srgb,
         "hashes": {str(_murmur2(n.lower().encode())): n for n in params}}
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c), encoding="utf-8")
    return c


def _vcompmat_vars(path):
    """Variables sueltas (con sus rangos) de un .vcompmat y sus includes, en orden de aparición."""
    out = {}
    try:
        txt = _cli_cached(["-i", str(_vpk_path()), "-f", path + "_c", "-o", "-", "-d"])
    except RuntimeError:
        return out, []
    doc = _kv3(txt[txt.find("<!-- kv3"):])
    incs, rolls, sets, copies = [], [], [], []

    def walk(o):
        if isinstance(o, dict):
            for inc in o.get("m_vecCompMatIncludes") or []:
                incs.append(inc)
            # Reglas «si tal variable vale X, pon tal valor» (p. ej. sin overlay, F_OVERLAY_TEXTURE = 0)
            if o.get("m_nMutatorCommandType") == "COMP_MAT_PROPERTY_MUTATOR_SET_VALUE" and o.get("m_vecConditions"):
                sets.append(o)
            # Y «copia tal variable de la skin a tal parámetro» (p. ej. sus propias máscaras de color a g_tMasks), solo
            # las de la textura de color que se compone: las de fuera son del material final (su oclusión, su normal)
            if (o.get("m_nMutatorCommandType") == "COMP_MAT_PROPERTY_MUTATOR_GENERATE_TEXTURE"
                    and o.get("m_strGenerateTexture_TargetParam") == "g_tColor"):
                def grab(x):
                    if isinstance(x, dict):
                        if (x.get("m_nMutatorCommandType") == "COMP_MAT_PROPERTY_MUTATOR_COPY_PROPERTY"
                                and x.get("m_strCopyProperty_InputContainerSrc") == "exposed_params"):
                            copies.append(x)
                        for y in x.values():
                            grab(y)
                    elif isinstance(x, list):
                        for y in x:
                            grab(y)
                grab(o.get("m_vecTexGenInstructions"))
            for v in o.get("m_vecLooseVariables") or []:
                if isinstance(v, dict) and v.get("m_strName"):
                    out[v["m_strName"]] = v
            # Solo las tiradas con el seed del objeto (las de g_nRandomSeedAlt / la otra mano van aparte)
            if (o.get("m_strRandomRollInputVars_SeedInputVar") or "").endswith(".g_nRandomSeed"):
                rolls.extend(o.get("m_vecRandomRollInputVars_InputVarsToRoll") or [])
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(doc)
    for inc in incs:                  # los includes, a la vez
        _warm(_vcompmat_vars, inc)
    for inc in incs:
        sub, sub_rolls = _vcompmat_vars(inc)
        for k, v in sub.items():
            if k == "__sets__":
                sets.extend(v)
            elif k == "__copies__":
                copies.extend(v)
            elif not k.startswith("__"):
                out.setdefault(k, v)
        if not rolls:
            rolls = sub_rolls
    out["__containers__"] = _containers(doc)
    out["__sets__"] = sets
    out["__copies__"] = copies
    return out, rolls


def _cond_ok(c, loose):
    """¿Se cumple una condición de una regla del .vcompmat? Solo «la variable vale X» (las demás, no)."""
    if c.get("m_nMutatorCondition") != "COMP_MAT_MUTATOR_CONDITION_INPUT_CONTAINER_VALUE_EQUALS":
        return False
    var = loose.get(c.get("m_strMutatorConditionContainerVarName") or "")
    if not isinstance(var, dict):
        return False
    _kind, val = _loose_value(var)
    want = str(c.get("m_strMutatorConditionContainerVarValue", "")).strip().lower()
    if isinstance(val, (int, float)):
        if want in ("true", "false"):
            eq = bool(val) == (want == "true")
        else:
            try:
                eq = float(val) == float(want)
            except ValueError:
                return False
    else:
        eq = str(val).lower() == want
    # m_bPassWhenTrue = false: la regla vale cuando NO es igual («si el brillo no es 0, enciéndelo»)
    return eq if c.get("m_bPassWhenTrue", True) else not eq


def _containers(doc):
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("m_nCompositeMaterialInputContainerSourceType") == "CONTAINER_SOURCE_TYPE_SPECIFIC_MATERIAL":
                found.append((o.get("m_strAlias"), o.get("m_strSpecificContainerMaterial")))
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(doc)
    return found


def _loose_value(v):
    t = v.get("m_nVariableType", "")
    if t.endswith("FLOAT1"):
        return "float", v.get("m_flValueFloatX", 0.0)
    if t.endswith(("FLOAT2", "FLOAT3", "FLOAT4")):
        return "vector", [v.get("m_flValueFloatX", 0.0), v.get("m_flValueFloatY", 0.0),
                          v.get("m_flValueFloatZ", 0.0), v.get("m_flValueFloatW", 0.0)]
    if t.endswith("COLOR4"):
        c = v.get("m_cValueColor4") or [255, 255, 255]
        return "vector", [c[0] / 255, c[1] / 255, c[2] / 255, 1.0]
    if t.endswith("INTEGER1"):
        return "int", v.get("m_nValueIntX", 0)
    if t.endswith("BOOLEAN"):
        return "int", 1 if v.get("m_bValueBoolean") else 0
    if t.endswith("RESOURCE_TEXTURE"):
        return "texture", v.get("m_strTextureRuntimeResourcePath")
    return None, None


def _bounds(v):
    t = v.get("m_nVariableType", "")
    if not v.get("m_bHasFloatBounds"):
        return None
    comps = "X" if t.endswith("FLOAT1") else "XY" if t.endswith("FLOAT2") else "XYZ"
    return [[v.get(f"m_flValueFloat{c}_Min", 0.0), v.get(f"m_flValueFloat{c}_Max", 0.0)] for c in comps]


def job(weapon, kit):
    return _jobs.get(f"{weapon}|{kit}")


def _mat_names(lite):
    """Nombre del .vmat de cada material del modelo (el glTF del visor solo los numera): con él se
    reconocen piezas como la lente de la mira."""
    try:
        g = json.loads(lite.with_name(lite.name.replace(".visor.gltf", ".gltf")).read_text(encoding="utf-8"))
        return [((mt.get("extras") or {}).get("vmat") or {}).get("Name") or "" for mt in g.get("materials", [])]
    except (OSError, ValueError):
        return []


def _ready(weapon, kit):
    """El manifiesto ya preparado (y al día) de un arma+skin, o None."""
    man = CACHE / "skins" / _safe(weapon) / _safe(kit) / "manifest.json"
    if not man.exists():
        return None
    try:
        m = json.loads(man.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if m.get("v") != VERSION or m.get("sv", 1) != SKIN_VERSION or m.get("stamp") != _vpk_stamp():
        return None
    if "mats" not in m:        # preparadas antes: se añaden los nombres sin rehacer nada
        m["mats"] = _mat_names(CACHE / m["model"])
        man.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return m


def _claim(weapon, kit):
    """Registra la preparación (o devuelve la que ya está en marcha). → (job, nuevo)"""
    key = f"{weapon}|{kit}"
    with _lock:
        j = _jobs.get(key)
        if j and j["state"] == "running":
            return j, False
        j = {"state": "running", "step": "Empezando…", "t": time.time(), "error": None}
        _jobs[key] = j
        return j, True


def _run(weapon, kit, j):
    try:
        m = _build(weapon, kit, CACHE / "skins" / _safe(weapon) / _safe(kit), j)
        j.update(state="done", step="Listo", manifest=m)
    except Exception as e:      # se enseña en el visor
        import traceback
        traceback.print_exc()
        j.update(state="error", error=str(e))


def prepare(weapon, kit, prefetch=False):
    """Lanza (o devuelve) la preparación de un arma+skin. Devuelve el estado o el manifiesto ya hecho.
    Con prefetch, la deja en una cola de baja prioridad (al pasar el ratón por una skin, tu inventario…):
    una cada vez, las últimas pedidas primero; si luego la eliges, ya está hecha o en marcha."""
    m = _ready(weapon, kit)
    if m:
        return {"state": "done", "manifest": m}
    if prefetch:
        with _lock:
            if f"{weapon}|{kit}" in _jobs and _jobs[f"{weapon}|{kit}"]["state"] == "running":
                return {"state": "running"}
            if (weapon, kit) in _queue:
                _queue.remove((weapon, kit))
            _queue.append((weapon, kit))
            while len(_queue) > 40:
                _queue.pop(0)
            global _qthread
            if not (_qthread and _qthread.is_alive()):
                _qthread = threading.Thread(target=_queue_worker, name="visor3d-cola", daemon=True)
                _qthread.start()
        return {"state": "queued"}
    j, new = _claim(weapon, kit)
    if new:
        threading.Thread(target=_run, args=(weapon, kit, j), name="visor3d-prep", daemon=True).start()
    return j


_queue = []
_qthread = None


def _queue_worker():
    while True:
        with _lock:
            if not _queue:
                return
            weapon, kit = _queue.pop()
        if not cli_path() or _ready(weapon, kit):
            continue
        j, new = _claim(weapon, kit)
        if new:
            _run(weapon, kit, j)


def _decode_textures(paths, dest):
    """Decodifica .vtex del VPK a PNG/EXR en dest (una sola llamada al CLI). Devuelve {ruta vtex: archivo}."""
    paths = sorted({p for p in paths if p})
    if not paths:
        return {}
    dest.mkdir(parents=True, exist_ok=True)

    def found():
        out = {}
        for p in paths:
            base = dest / Path(p).with_suffix("")
            for ext in (".png", ".exr"):
                f = Path(str(base) + ext)
                try:
                    if f.stat().st_mtime >= vpk_t:     # sacada después de la última actualización de CS2
                        out[p] = f
                        break
                except OSError:
                    pass
        return out
    try:
        vpk_t = _vpk_path().stat().st_mtime
    except (OSError, AttributeError):
        vpk_t = float("inf")
    # Las texturas comunes (suciedad, desgaste, color y normal del arma…) son las mismas en todas las skins: solo
    # se sacan las que falten. El candado evita que dos preparaciones escriban el mismo archivo a la vez.
    with _tex_lock:                 # un candado por carpeta: los iconos del buscador no frenan a las skins
        lk = _tex_locks.setdefault(str(dest), threading.Lock())
    with lk:
        out = found()
        missing = [p for p in paths if p not in out]
        if missing:
            _cli(["-i", str(_vpk_path()), "-f", ",".join(p + "_c" for p in missing), "-o", str(dest), "-d", "-q"])
            out = found()
    return out


def _model(model_path, wdir, j):
    """Exporta el modelo a glTF (con sus materiales, para saber qué malla usa cuál) una vez por arma."""
    mdir = wdir / "model"
    gl = list(mdir.rglob("*.gltf")) if mdir.exists() else []
    gl = [g for g in gl if not g.stem.endswith("_physics")]
    if not gl:
        j["step"] = "Extrayendo el modelo del arma…"
        _cli(["-i", str(_vpk_path()), "-f", model_path + "_c", "-o", str(mdir),
              "--gltf_export_format", "gltf", "--gltf_export_materials", "-q"], timeout=900)
        gl = [g for g in mdir.rglob("*.gltf") if not g.stem.endswith("_physics")]
        for p in mdir.rglob("*_physics.*"):
            p.unlink(missing_ok=True)
    if not gl:
        raise RuntimeError("No se pudo extraer el modelo")
    return gl[0]


# Pasadas de la composición: qué fija cada una, cómo se guarda la salida (cs2_post) y en qué textura.
# Armas (csgo_customweapon): color y (rugosidad, metal). Guantes (csgo_customglove, F_OUTPUT_MODE):
# 0 color, 1 normal octaédrica, 2 (_, metal, tela), 3 oclusión, 4 rugosidad.
WEAPON_PASSES = [
    {"rt": "color", "over": {"F_ROUGHNESS_MODE": 0, "F_SEPARATE_CHANNEL_INPUTS": 1}, "post": 3},
    {"rt": "rough", "over": {"F_ROUGHNESS_MODE": 1, "F_SEPARATE_CHANNEL_INPUTS": 1}, "post": 2},
]
# Skins nuevas (sus texturas dicen si son color): CS2 compone en lineal (los colores pasan por SrgbGammaToLinear y el
# dibujo de color se lee en sRGB) y escribe en una textura sRGB: aquí, post 0. En gamma (post 3) los colores lisos
# salían dos veces oscuros y las capas con niveles de albedo (overlay en modo 1-3) se apagaban: Galil AR | Huevo de
# petirrojo, MP5-SD | Semitono tropical, AK-47 | Polycam verde…
WEAPON_PASSES_LINEAR = [dict(WEAPON_PASSES[0], post=0), WEAPON_PASSES[1]]
GLOVE_PASSES = [
    {"rt": "color", "over": {"F_OUTPUT_MODE": 0}, "post": 3},
    {"rt": "rough", "over": {"F_OUTPUT_MODE": 4}, "post": 4, "ch": [0, 0]},
    {"rt": "metal", "over": {"F_OUTPUT_MODE": 2}, "post": 4, "ch": [1, 1]},
    {"rt": "normal", "over": {"F_OUTPUT_MODE": 1}, "post": 5},
    {"rt": "ao", "over": {"F_OUTPUT_MODE": 3}, "post": 1},
]


def _shader_args(paint_vmat, combo):
    return ["-i", str(_vpk_path()), "-f", paint_vmat + "_c", "--shader_combo", combo, "-q"]


def _build(weapon, kit, out_dir, j):
    if not cli_path():
        raise RuntimeError("Falta Source 2 Viewer CLI")
    cat = catalog()
    w = next((x for x in cat["weapons"] if x["id"] == weapon), None)
    k = cat["kits"].get(kit)
    if not w or not k:
        raise RuntimeError("Arma o skin desconocida")
    glove = bool(w.get("glove"))
    comp_path = k.get("comp") or (f"gloves/paints/{kit}.vcompmat" if glove else f"weapons/paints/legacy/{kit}.vcompmat")
    # Mientras se extrae el modelo, se adelanta lo de la skin: su .vcompmat y, en su ruta habitual, su material
    # de pintura y el shader (si la skin dice otra ruta, se lee luego esa)
    guess = f"gloves/paints/{kit}.vmat" if glove else f"materials/models/weapons/customization/paints/vmats/{kit}.vmat"
    _warm(_vcompmat_vars, comp_path)
    _warm(_mat_params, guess)
    if not glove:
        _warm(_cli_cached, _shader_args(guess, ""))
    wdir = CACHE / "armas" / _safe(weapon)
    gltf = _model(w["model"].replace(".vmdl", ".vmdl"), wdir, j)
    g = json.loads(gltf.read_text(encoding="utf-8"))
    # Mallas: legacy (UV antiguos) o HD, según la skin
    want = "legacy" if k["legacy"] else "hd"
    meshes = [m.get("name", "") for m in g.get("meshes", [])]
    has_variants = any(n.endswith(("_legacy", ".body_legacy")) for n in meshes) and \
        any(n.endswith(("_hd", ".body_hd")) for n in meshes)
    show = [n for n in meshes if not has_variants or not re.search(r"(legacy|hd)$", n) or n.endswith(want)]
    if glove and any(n.endswith("viewmodel") for n in meshes):     # guantes: los de primera persona
        show = [n for n in meshes if n.endswith("viewmodel")]
    # Material del arma que pinta la skin (el que tiene composite_inputs) en las mallas que se ven
    targets = {}
    for mi, mat in enumerate(g.get("materials", [])):
        vm = ((mat.get("extras") or {}).get("vmat") or {})
        targets[mi] = vm.get("Name")
    used = set()
    for m in g.get("meshes", []):
        if m.get("name") in show:
            for p in m.get("primitives", []):
                if p.get("material") is not None:
                    used.add(p["material"])
    j["step"] = "Leyendo los materiales…"
    for mi in sorted(used):           # todos a la vez
        if targets.get(mi) and "sticker_gaps" not in targets[mi]:
            _warm(_mat_params, targets[mi])
    target_mat, target_params, comp_params, tmats = None, None, None, []
    empty = {"int": {}, "float": {}, "vector": {}, "texture": {}, "string": {}}
    for mi in sorted(used):
        name = targets.get(mi)
        if not name or "sticker_gaps" in name:
            continue
        prm = _mat_params(name)
        ci = prm["string"].get("composite_inputs")
        if ci and not glove:
            target_mat, target_params, comp_params = mi, prm, _mat_params(ci)
            tmats = [mi]
            break
        if glove and prm["string"].get("composite_target"):     # guante izquierdo y derecho: la misma textura
            tmats.append(mi)
            if target_mat is None:
                target_mat, target_params, comp_params = mi, prm, empty
    if target_mat is None:
        raise RuntimeError("Este modelo no tiene entradas para skins")
    # La skin: su .vcompmat (variables y rangos del seed) y el material de pintura
    j["step"] = "Leyendo la skin…"
    loose, rolls = _vcompmat_vars(comp_path)
    conts = loose.get("__containers__", [])
    paint_vmat = next((m for a, m in conts if a == "paint"), None) or \
        next((m for a, m in conts if (a or "").startswith("paint")), None) or \
        (f"gloves/paints/{kit}.vmat" if glove else f"materials/models/weapons/customization/paints/vmats/{kit}.vmat")
    paint = _mat_params(paint_vmat)
    # Guantes nuevos: la plantilla (paint_compositor) pone el shader y la skin es un material aparte
    # (m_strResourceMaterial) con sus texturas y valores; las features de la plantilla siguen a las de la skin
    res = (loose.get("m_strResourceMaterial") or {}).get("m_strResourceMaterial")
    combo = ""
    if res:
        skin = _mat_params(res)
        for n in [n for n in paint["int"] if n.startswith("F_")]:
            if n not in ("F_ANISOTROPIC_GLOSS", "F_CLOTH_SHADING", "F_BACKWARDS_COMPATIBILITY"):
                paint["int"][n] = skin["int"].get(n, 0)
        for kind in ("int", "float", "vector", "texture"):
            paint[kind].update(skin[kind])
        combo = ",".join(f"S_{n[2:]}=1" for n in ("F_BACKWARDS_COMPATIBILITY", "F_TINT_ID") if paint["int"].get(n))
    # Orden de CS2: material de pintura <- variables de la skin <- composite_inputs del arma
    params = {"int": dict(paint["int"]), "float": dict(paint["float"]), "vector": dict(paint["vector"]),
              "texture": dict(paint["texture"])}
    bounds = {}
    for n, v in loose.items():
        if n.startswith("__"):
            continue
        kind, val = _loose_value(v)
        if kind and val is not None:
            params[kind][n] = val
        b = _bounds(v)
        if b:
            bounds[n] = b
    for kind in ("int", "float", "vector", "texture"):
        params[kind].update(comp_params[kind])
    # Tipo de cada textura de la skin (las nuevas lo dicen): COLOR va en sRGB; máscaras, rugosidad y demás, tal cual.
    # Con eso la composición va en lineal, como en CS2 (las antiguas no lo traen y siguen en gamma, ver WEAPON_PASSES)
    ttype = {n: v["m_nTextureType"] for n, v in loose.items()
             if not n.startswith("__") and isinstance(v, dict) and v.get("m_nTextureType")}
    # Copias de la skin que pisan lo del arma si se cumple su condición: las máscaras de color propias
    # (g_bOverrideDefaultMasks -> g_tPaintByNumberMasks a g_tMasks; sin esto, Galil AR | Huevo de petirrojo y
    # MP5-SD | Semitono tropical repartían los colores por las piezas con las máscaras por defecto), la oclusión
    # propia o la normal del dibujo
    for cp in loose.get("__copies__", []):
        src, dst = cp.get("m_strCopyProperty_InputContainerProperty"), cp.get("m_strCopyProperty_TargetProperty")
        var = loose.get(src or "")
        if not dst or not isinstance(var, dict) or not all(_cond_ok(c, loose) for c in cp.get("m_vecConditions") or []):
            continue
        kind, val = _loose_value(var)
        if kind and val is not None:
            params[kind][dst] = val
            if var.get("m_nTextureType"):
                ttype[dst] = var["m_nTextureType"]
    # Reglas condicionales de la skin, como hace CS2 al montarla: «sin overlay → F_OVERLAY_TEXTURE = 0», igual con
    # el metal, la rugosidad y el nacarado. Sin esto, el shader llevaba la capa de overlay con su textura gris por
    # defecto y tapaba todo el dibujo (p. ej. AK-47 | Ejecución automática y el resto de skins con esa plantilla).
    static_over = {}
    for rule in loose.get("__sets__", []):
        sv = rule.get("m_nSetValue_Value") or {}
        name = sv.get("m_strName")
        if not name or name == "F_ROUGHNESS_MODE" or not all(_cond_ok(c, loose) for c in rule.get("m_vecConditions") or []):
            continue
        kind, val = _loose_value(sv)
        if kind is None or val is None:
            continue
        if name.startswith("F_") and params["int"].get(name) != val:
            static_over[name] = int(val)
        params[kind][name] = val
    # Las features que cambian así y son combos estáticos de este shader (otras, como F_GLITTER, son del material
    # final del arma) piden su versión del shader: la misma que usa el juego para esta skin
    j["step"] = "Descompilando el shader de CS2…"
    sh = _cli_cached(_shader_args(paint_vmat, combo))
    nm = re.search(r'Shader "([^".]+)', sh)
    feats = set(_shader_info(nm.group(1) if nm else "csgo_customweapon").get("features", []))
    static_over = {n: v for n, v in static_over.items() if n in feats}
    if static_over:
        combo2 = ",".join(x for x in [combo] + [f"S_{n[2:]}={v}" for n, v in sorted(static_over.items())] if x)
        try:
            sh = _cli_cached(_shader_args(paint_vmat, combo2))
        except RuntimeError:
            pass        # sin esa versión, la de siempre
    cut = sh.find("// PixelShader program")
    ps_src = sh[cut:] if cut >= 0 else sh
    ps = translate_ps(ps_src)
    vs = translate_vs(sh[:cut]) if cut > 0 else None
    shader_name = re.search(r'Shader "([^".]+)', sh)
    info = _shader_info(shader_name.group(1) if shader_name else "csgo_customweapon")
    # Los nombres de los parámetros sueltos y del material también pueden salir en las expresiones
    hashes = dict(info["hashes"])
    for kind in ("float", "int", "vector"):
        for n in params[kind]:
            hashes.setdefault(str(_murmur2(n.lower().encode())), n)
    # Texturas: las de la composición y las del arma (normal y oclusión) para el material final
    j["step"] = "Extrayendo texturas…"
    need = {n: params["texture"].get(n) for n in ps["textures"]}
    if target_params["texture"].get("g_tMetalness"):
        need.setdefault("g_tMetalness", target_params["texture"]["g_tMetalness"])
    final = {n: target_params["texture"].get(n) for n in ("g_tNormal", "g_tAmbientOcclusion")}
    if glove:       # la normal y la oclusión las saca la propia composición (pasadas)
        final = {}
    tdir = CACHE / "tex"
    files = _decode_textures(list(need.values()) + list(final.values()), tdir)
    rel = lambda p: files[p].relative_to(CACHE).as_posix() if p in files else None   # noqa: E731
    # Modelo: copia del glTF sin texturas (el visor pone las suyas); los materiales quedan como índices
    lite = gltf.with_name(gltf.stem + ".visor.gltf")
    if not lite.exists():
        g2 = {k2: v for k2, v in g.items() if k2 not in ("images", "textures", "samplers")}
        g2["materials"] = [{"name": f"m{i}"} for i in range(len(g.get("materials", [])))]
        lite.write_text(json.dumps(g2), encoding="utf-8")
    gl_rel = lite.relative_to(CACHE).as_posix()
    u = {}
    for un in ps["uniforms"]:
        n = un["name"]
        for kind in ("float", "int", "vector"):
            if n in params[kind]:
                u[n] = params[kind][n]
                break
    m = {
        "v": VERSION, "sv": SKIN_VERSION, "stamp": _vpk_stamp(), "weapon": weapon, "kit": kit, "name": k["tag"],
        "weapon_name": w["name"], "wmin": k["wmin"], "wmax": k["wmax"], "style": k["style"],
        "model": gl_rel, "show": show, "target_material": target_mat, "targets": tmats,
        "mats": [targets.get(i) or "" for i in range(len(g.get("materials", [])))],
        "glove": glove, "passes": GLOVE_PASSES if glove else (WEAPON_PASSES_LINEAR if ttype else WEAPON_PASSES),
        "shader": {"frag": ps["frag"], "uniforms": ps["uniforms"], "inputs": ps["inputs"],
                   "vert": vs and vs["vert"], "vs_uniforms": vs["uniforms"] if vs else [],
                   "textures": {n: {"file": rel(p), "srgb": (ttype[n] == "INPUT_TEXTURE_TYPE_COLOR" if n in ttype and not glove
                                                             else info.get("srgb", {}).get(n, n in SRGB)),
                                    "sampler": ps["samplers"].get(n, "")}
                                for n, p in need.items()}},
        "values": u, "params": {kd: params[kd] for kd in ("float", "int", "vector")},
        "rolls": rolls, "bounds": bounds,
        "shader_params": info["params"], "hashes": hashes, "features": info.get("features", []),
        "final": {n: rel(p) for n, p in final.items()},
        "weapon_length": params["float"].get("g_flWeaponLength1", params["float"].get("g_flWeaponLength", 36.0)),
        "uv_scale": params["float"].get("g_flUvScale1", params["float"].get("g_flUvScale", 1.0)),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    (out_dir / "shader_ps_original.txt").write_text(ps_src, encoding="utf-8")
    return m


def file_path(rel):
    """Ruta segura dentro de la caché (para servir modelos y texturas)."""
    p = (CACHE / rel).resolve()
    if CACHE.resolve() not in p.parents:
        return None
    return p if p.is_file() else None


def wear_name(f, en=False):
    for top, es, eng in WEAR_NAMES:
        if f < top:
            return eng if en else es
    return WEAR_NAMES[-1][2 if en else 1]


# ------------------------------------------------------------------ cielos HDR de los mapas (luz y reflejos)
# Son los mismos cielos que usa CS2 en cada mapa (materials/skybox/*.vtex_c, panorámicas HDR). Se sacan de tu
# instalación la primera vez que eliges uno y se guardan como EXR en la caché; no se descarga nada.
SKIES = [
    ("mirage", "Mirage", "materials/skybox/sky_de_mirage_exr_"),
    ("dust2", "Dust II", "materials/skybox/sky_de_dust2_exr_"),
    ("anubis", "Anubis", "materials/skybox/sky_de_annubis_exr_"),
    ("inferno", "Inferno", "materials/skybox/test/s2_de_inferno_sky01_exr_"),
    ("nuke", "Nuke", "materials/skybox/sky_de_nuke_exr_"),
    ("overpass", "Overpass", "materials/skybox/sky_de_overpass_01_exr_"),
    ("vertigo", "Vertigo", "materials/skybox/sky_de_vertigo_exr_"),
    ("train", "Train", "materials/skybox/sky_de_train03_exr_"),
    ("italy", "Italy", "materials/skybox/cs_italy_s2_skybox_sunset_2_exr_"),
    ("office", "Office", "materials/skybox/sky_cs_office_45_0_exr_"),
]
_sky_lock = threading.Lock()


def skies():
    return [{"id": i, "name": n} for i, n, _ in SKIES]


def sky(sid):
    """Ruta (dentro de la caché) del EXR del cielo de un mapa; lo extrae si aún no está."""
    found = next((s for s in SKIES if s[0] == sid), None)
    if not found:
        raise ValueError("cielo desconocido")
    out = CACHE / "cielos" / f"{sid}.exr"
    with _sky_lock:
        if not out.is_file():
            import vpk
            pak = vpk.open(str(_vpk_path()))
            src = next((n for n in pak if n.startswith(found[2]) and n.endswith(".vtex_c")), None)
            if not src:
                raise RuntimeError("Este cielo no está en tu CS2")
            tmp = CACHE / "cielos" / "_tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True, exist_ok=True)
            try:
                _cli(["-i", str(_vpk_path()), "-f", src, "-o", str(tmp), "-d", "-q"], timeout=300)
                exr = next(tmp.rglob("*.exr"), None)
                if not exr:
                    raise RuntimeError("No se pudo extraer el cielo")
                shutil.move(str(exr), str(out))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    return f"cielos/{sid}.exr"


# ------------------------------------------------------------------ pegatinas y llaveros (editor del visor)
# Todas las del juego, de su items_game.txt. La imagen de cada pegatina es su icono del inventario
# (panorama/images/econ/stickers/…_png, con transparencia) y el llavero es su modelo 3D con la cadena.
EXTRAS_VERSION = 4
_extras_lock = threading.Lock()
_RAR_COL = {"common": "#b0c3d9", "uncommon": "#5e98d9", "rare": "#4b69ff", "mythical": "#8847ff",
            "legendary": "#d32ce6", "ancient": "#eb4b4b", "immortal": "#e4ae39", "contraband": "#e4ae39"}


_LOC_LINE = re.compile(r'\s*"([^"]+)"\s+"(.*)"\s*(?:\[[^\]]*\])?\s*(?://.*)?$')


def _loc_pairs(text):
    """Pares «clave» «texto» de los archivos de idioma de CS2, línea a línea. Con una sola expresión sobre todo el
    archivo, un texto con comillas raras desincronizaba la lectura y se perdían dos tercios de los nombres
    (la Desert Eagle «Dragón Kumicho» salía como aq_deserteagle_kumichodragon)."""
    for line in text.splitlines():
        m = _LOC_LINE.match(line)
        if m:
            yield m.group(1), m.group(2)


def _localization(pak, lang):
    loc = {}
    for name in (f"resource/csgo_{'english' if lang == 'en' else 'spanish'}.txt", "resource/csgo_english.txt"):
        try:
            raw = pak.get_file(name).read()
        except Exception:
            continue
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
        for k, v in _loc_pairs(text):
            loc.setdefault(k.lower(), v)
    return loc


def extras_catalog(lang="es"):
    """Pegatinas y llaveros del juego: [{id, name, mat|model, color}]."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"extras{EXTRAS_VERSION}-{lang}.json"
    stamp = _vpk_stamp()
    if f.exists():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp:
                return c
        except ValueError:
            pass
    import vpk
    pak = vpk.open(str(_vpk_path()))
    ig = _kv1(pak.get_file("scripts/items/items_game.txt").read().decode("utf-8", "replace"))["items_game"]
    loc = _localization(pak, lang)
    have = {n[len("panorama/images/econ/stickers/"):-len("_png.vtex_c")] for n in pak
            if n.startswith("panorama/images/econ/stickers/") and n.endswith("_png.vtex_c")}
    stickers = []
    for idx, k in (ig.get("sticker_kits") or {}).items():
        if not isinstance(k, dict) or not k.get("sticker_material") or k["sticker_material"] not in have:
            continue
        key = (k.get("item_name") or "").lstrip("#").lower()
        name = loc.get(key)
        if not name:   # variantes sin nombre propio en el juego: el de la pegatina base + la variante
            m = re.match(r"(.+)_(gold|holo|foil|glitter|lenticular|paper|embroidered)$", key)
            if m and loc.get(m.group(1)):
                es_ = lang != "en"
                var = {"gold": "Oro" if es_ else "Gold", "holo": "Holo", "foil": "Foil", "glitter": "Brillo" if es_ else "Glitter",
                       "lenticular": "Lenticular", "paper": "Papel" if es_ else "Paper", "embroidered": "Bordada" if es_ else "Embroidered"}[m.group(2)]
                name = f"{loc[m.group(1)]} ({var})"
        name = name or k.get("name")
        stickers.append({"id": int(idx), "name": name, "mat": k["sticker_material"],
                         "color": _RAR_COL.get(k.get("item_rarity") or "", "#b0c3d9")})
    stickers.sort(key=lambda s: -s["id"])           # las más nuevas primero
    keychains = []
    for idx, k in (ig.get("keychain_definitions") or {}).items():
        if not isinstance(k, dict) or not k.get("pedestal_display_model"):
            continue
        name = loc.get((k.get("loc_name") or "").lstrip("#").lower()) or k.get("name")
        keychains.append({"id": int(idx), "name": name, "model": k["pedestal_display_model"],
                          "img": k.get("image_inventory") or "", "color": _RAR_COL.get(k.get("item_rarity") or "", "#b0c3d9")})
    keychains.sort(key=lambda s: -s["id"])
    c = {"stamp": stamp, "stickers": stickers, "keychains": keychains}
    f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    for old in CACHE.glob(f"extras*-{lang}.json"):   # versiones anteriores del catálogo
        if old != f:
            old.unlink(missing_ok=True)
    return c


def extras_images(kind, ids, lang="es"):
    """Imágenes (PNG en la caché) de varias pegatinas o llaveros, sacadas en una sola llamada al CLI."""
    cat = extras_catalog(lang)
    items = {x["id"]: x for x in cat["stickers" if kind == "sticker" else "keychains"]}
    want = {}
    for i in ids[:80]:
        it = items.get(int(i))
        if not it:
            continue
        src = f"panorama/images/econ/stickers/{it['mat']}_png.vtex" if kind == "sticker" else f"panorama/images/{it['img']}_png.vtex"
        want[int(i)] = src
    dest = CACHE / "extras_img"
    out, need = {}, []
    for i, src in want.items():
        p = dest / (src[:-len(".vtex")] + ".png")
        if p.is_file():
            out[i] = p.relative_to(CACHE).as_posix()
        else:
            need.append((i, src))
    if need:
        with _extras_lock:
            got = _decode_textures([s for _, s in need], dest)
        for i, src in need:
            if src in got:
                out[i] = got[src].relative_to(CACHE).as_posix()
    return out


def skin_images(keys):
    """Vistas previas (WebP de 256 px en la caché) de varias armas+skin «arma:skin», sacadas del VPK en una sola
    llamada al CLI. Son los iconos que genera CS2 para el inventario."""
    cat = catalog()
    icons = {f"{w['id']}:{s['kit']}": s.get("img") for w in cat["weapons"] for s in w["skins"]}
    dest = CACHE / "skin_img"
    out, need = {}, {}
    for key in keys[:80]:
        src = icons.get(key)
        if not src:
            continue
        f = dest / (_safe(key.replace(":", "__")) + ".webp")
        if f.is_file():
            out[key] = f.relative_to(CACHE).as_posix()
        else:
            need[key] = src
    if need:
        from PIL import Image
        tmp = CACHE / "skin_img_png"
        with _icons_lock:           # aparte del de pegatinas: los iconos que se sacan por detrás no las frenan
            got = _decode_textures(list(need.values()), tmp)
        dest.mkdir(parents=True, exist_ok=True)
        for key, src in need.items():
            png = got.get(src)
            if not png:
                continue
            f = dest / (_safe(key.replace(":", "__")) + ".webp")
            try:
                with Image.open(png) as im:
                    im = im.convert("RGBA")
                    im.thumbnail((256, 256), Image.LANCZOS)
                    im.save(f, "WEBP", quality=82, method=4)
                png.unlink(missing_ok=True)
                out[key] = f.relative_to(CACHE).as_posix()
            except OSError:
                pass
    return out


_warm_imgs = None
_icons_lock = threading.Lock()


def warm_skin_images():
    """Saca por detrás las vistas previas de todas las skins (una vez; ~17 MB), en tandas pequeñas para que las
    que pide el buscador no esperen mucho a que acabe una."""
    global _warm_imgs
    with _lock:
        if _warm_imgs and _warm_imgs.is_alive() or not cli_path() or not _vpk_path():
            return
        _warm_imgs = threading.Thread(target=_warm_imgs_run, name="visor3d-iconos", daemon=True)
        _warm_imgs.start()


def _warm_imgs_run():
    try:
        keys = [f"{w['id']}:{sk['kit']}" for w in catalog()["weapons"] for sk in w["skins"]]
        dest = CACHE / "skin_img"
        keys = [k for k in keys if not (dest / (_safe(k.replace(":", "__")) + ".webp")).is_file()]
        for i in range(0, len(keys), 30):
            skin_images(keys[i:i + 30])
    except Exception as e:      # solo adelantaba trabajo: el buscador las pedirá al verlas
        print("[visor3d] vistas previas:", e)


def keychain_model(kid, lang="es"):
    """glTF (con sus texturas) del modelo de un llavero; se extrae la primera vez."""
    it = next((x for x in extras_catalog(lang)["keychains"] if x["id"] == int(kid)), None)
    if not it:
        raise ValueError("llavero desconocido")
    d = CACHE / "llaveros" / _safe(str(it["id"]))
    gl = [g for g in d.rglob("*.gltf") if not g.stem.endswith("_physics")] if d.exists() else []
    if not gl:
        with _extras_lock:
            _cli(["-i", str(_vpk_path()), "-f", it["model"] + "_c", "-o", str(d),
                  "--gltf_export_format", "gltf", "--gltf_export_materials", "-q"], timeout=300)
        gl = [g for g in d.rglob("*.gltf") if not g.stem.endswith("_physics")]
    if not gl:
        raise RuntimeError("No se pudo extraer el llavero")
    return gl[0].relative_to(CACHE).as_posix()


def weapon_attachments(weapon, lang="es"):
    """Puntos de anclaje del arma que usa el juego para el contador StatTrak y la etiqueta de nombre («stattrak»,
    «stattrak_legacy», «nametag»…): hueso, posición (pulgadas) y giro (pitch, yaw, roll en grados)."""
    w = next((x for x in catalog(lang)["weapons"] if x["id"] == weapon), None)
    if not w:
        raise ValueError("arma desconocida")
    f = CACHE / "marcas" / f"anclajes-{_safe(weapon)}.json"
    stamp = _vpk_stamp()
    if f.is_file():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp:
                return c
        except ValueError:
            pass
    with _extras_lock:
        out = _cli(["-i", str(_vpk_path()), "-f", w["model"] + "_c", "-d", "-o", "-"], timeout=600)
    att = {}
    for blk in re.split(r'_class = "Attachment"', out)[1:]:
        blk = blk.split("}")[0]
        g = lambda k: (re.search(k + r' = (\[[^\]]*\]|"[^"]*")', blk) or [None, None])[1]
        name = (g("name") or "").strip('"')
        if not re.match(r"(stattrak|nametag)", name):
            continue
        nums = lambda t: [float(x) for x in re.findall(r"-?[\d.]+(?:e-?\d+)?", t or "")]
        att[name] = {"bone": (g("parent_bone") or "").strip('"'), "o": nums(g("relative_origin"))[:3],
                     "a": nums(g("relative_angles"))[:3]}
    c = {"stamp": stamp, "weapon": weapon, "knife": bool(w.get("knife")), "att": att}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c), encoding="utf-8")
    return c


# ------------------------------------------------------------------ inventario, precios y primera persona

def decode_certificate(hexstr):
    """«Item Certificate» del inventario de Steam (el mismo bloque que usa «Inspeccionar en el juego»): bytes XOR con
    el primero, protobuf CEconItemPreviewDataBlock en medio y 4 bytes de comprobación al final."""
    import struct
    from . import proto
    b = bytes.fromhex(hexstr)
    x = bytes(c ^ b[0] for c in b)
    m = proto.decode(x[1:-4])
    f32 = lambda u: struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]
    one = lambda d, k, dflt=None: d.get(k, [dflt])[0]

    def sticker(raw):
        d = proto.decode(raw)
        flt = lambda k, dflt=0.0: f32(one(d, k)) if k in d else dflt
        return {"slot": one(d, 1, 0), "id": one(d, 2, 0), "wear": flt(3), "scale": flt(4, 1.0), "rot": flt(5),
                "ox": flt(7), "oy": flt(8), "oz": flt(9), "pattern": one(d, 12, 0) or one(d, 10, 0)}
    name = one(m, 11)
    return {"def": one(m, 3, 0), "paint": one(m, 4, 0), "quality": one(m, 6, 0), "rarity": one(m, 5, 0),
            "wear": f32(one(m, 7)) if 7 in m else None, "seed": one(m, 8, 0),
            "stattrak": one(m, 10) if 9 in m or 10 in m else None,
            "name": name.decode("utf-8", "replace") if isinstance(name, bytes) else None,
            "stickers": [sticker(s) for s in m.get(12, [])], "keychains": [sticker(s) for s in m.get(20, [])]}


_inv_cache = {}


def visor_inventory(lang="es"):
    """Armas, cuchillos y guantes de tu inventario público de Steam con sus datos exactos (float, patrón,
    pegatinas con su posición, llavero, StatTrak y nombre), listos para el visor, y su precio orientativo."""
    from . import inventory
    sid = inventory.my_steamid()
    if not sid:
        raise ValueError("No sé cuál es tu cuenta de Steam todavía")
    hit = _inv_cache.get((sid, lang))
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    props = {}
    assets, descs = inventory.fetch_inventory(sid, props)
    cat = catalog(lang)
    by_def = {w["def"]: w for w in cat["weapons"] if w.get("def")}
    by_paint = {k["id"]: name for name, k in cat["kits"].items()}
    try:
        pr, rate = inventory.prices(), inventory.eur_rate()
    except Exception:
        pr, rate = {}, None
    out = []
    for a in assets:
        cert = next((p.get("string_value") for p in props.get(a["assetid"], []) if p.get("propertyid") == 6), None)
        if not cert:
            continue
        try:
            d = decode_certificate(cert)
        except Exception:
            continue
        w = by_def.get(d["def"])
        if not w:
            continue
        kit = by_paint.get(d["paint"]) if d["paint"] else None
        skins = {s["kit"] for s in w["skins"]}
        if kit and kit not in skins:   # versión de cuchillo del mismo acabado (aq_oiled / aq_oiled_knife)
            kit = next((k for k in (kit + "_knife", kit[:-6] if kit.endswith("_knife") else "") if k in skins), None)
        if d["paint"] and not kit:
            continue
        dsc = descs.get((a["classid"], a["instanceid"])) or {}
        mh = dsc.get("market_hash_name")
        p = pr.get(mh) if mh else None
        out.append({"asset": a["assetid"], "weapon": w["id"], "kit": kit, "label": dsc.get("market_name") or dsc.get("name") or w["name"],
                    "icon": dsc.get("icon_url"), "color": "#" + dsc["name_color"] if dsc.get("name_color") else None,
                    "eur": round(p[0] / 100 * rate, 2) if p and rate else None, **d})
    out.sort(key=lambda x: -(x["eur"] or 0))
    res = {"items": out, "count": len(out)}
    _inv_cache[(sid, lang)] = (time.time(), res)
    return res


_EXTERIOR = ((.07, "Factory New"), (.15, "Minimal Wear"), (.38, "Field-Tested"), (.45, "Well-Worn"), (1.01, "Battle-Scarred"))


def market_price(weapon, kit=None, wear=None, stattrak=False, stickers=(), keychain=None):
    """Precio orientativo (lo más barato publicado en CSFloat, en euros) del arma con esa skin y desgaste y de cada
    pegatina y llavero. Los nombres son los del Mercado de Steam (en inglés)."""
    from . import inventory
    cat = catalog("en")
    w = next((x for x in cat["weapons"] if x["id"] == weapon), None)
    if not w:
        raise ValueError("arma desconocida")
    star = "★ " if w["knife"] or w.get("glove") else ""
    st_ = "StatTrak™ " if stattrak and not w.get("glove") else ""
    if kit:
        k = cat["kits"].get(kit)
        ext = next(n for lim, n in _EXTERIOR if (wear if wear is not None else .15) < lim)
        name = f"{star}{st_}{w['name']} | {k['tag'] if k else kit} ({ext})"
    else:
        name = f"{star}{st_}{w['name']}"
    pr, rate = inventory.prices(), inventory.eur_rate()
    eur = lambda n: round(pr[n][0] / 100 * rate, 2) if n in pr else None
    # en el mercado casi todos los cuchillos llevan «Knife» en el nombre («Falchion Knife»), aunque el juego no
    if w["knife"] and name not in pr and " Knife" not in name:
        alt = name.replace(f"{w['name']}", f"{w['name']} Knife", 1)
        if alt in pr:
            name = alt
    # Skins de colección (el Desteñido del AWP…) no salen nunca en StatTrak: se da el precio de la normal y se avisa
    no_st = bool(st_) and name not in pr and name.replace(st_, "", 1) in pr
    if no_st:
        name = name.replace(st_, "", 1)
    ex = extras_catalog("en")
    sk = {s["id"]: s["name"] for s in ex["stickers"]}
    kc = {s["id"]: s["name"] for s in ex["keychains"]}
    sts = [{"id": i, "name": f"Sticker | {sk.get(i, '?')}", "eur": eur(f"Sticker | {sk.get(i, '')}")} for i in stickers]
    kcs = {"id": keychain, "name": f"Charm | {kc.get(keychain, '?')}", "eur": eur(f"Charm | {kc.get(keychain, '')}")} if keychain else None
    out = {"item": {"name": name, "eur": eur(name)}, "stickers": sts, "keychain": kcs, "no_st": no_st}
    known = [x["eur"] for x in [out["item"], *sts, *([kcs] if kcs else [])] if x["eur"] is not None]
    # Sin precio de la skin no hay total: antes salía «0,00 €»
    out["total"] = round(sum(known), 2) if out["item"]["eur"] is not None or not kit else None
    return out


def skin_prices(keys):
    """Precio orientativo «desde» (lo más barato publicado en CSFloat, en euros, con cualquier desgaste y sin
    StatTrak) de varias skins «arma:skin» y pegatinas o llaveros «sticker:id» / «keychain:id». → {clave: eur o None}"""
    from . import inventory
    pr, rate = inventory.prices(), inventory.eur_rate()
    cat = catalog("en")
    ws = {w["id"]: w for w in cat["weapons"]}
    ex = None
    out = {}
    for key in keys[:400]:
        kind, _, rest = key.partition(":")
        if kind in ("sticker", "keychain"):
            if ex is None:
                e = extras_catalog("en")
                ex = {"sticker": {str(x["id"]): "Sticker | " + x["name"] for x in e["stickers"]},
                      "keychain": {str(x["id"]): "Charm | " + x["name"] for x in e["keychains"]}}
            n = ex[kind].get(rest)
            out[key] = round(pr[n][0] / 100 * rate, 2) if n in pr else None
            continue
        w, k = ws.get(kind), cat["kits"].get(rest)
        if not w or not k:
            continue
        if re.search(r"ruby|sapphire|blackpearl|emerald", rest):
            out[key] = None         # el mercado no separa las gemas del resto de fases: su precio engañaría
            continue
        star = "★ " if w["knife"] or w.get("glove") else ""
        bases = [f"{star}{w['name']} | {k['tag']}"]
        if w["knife"] and " Knife" not in w["name"]:     # en el mercado: «Falchion Knife»
            bases.append(f"{star}{w['name']} Knife | {k['tag']}")
        found = [pr[f"{b} ({ext})"][0] for b in bases for _, ext in _EXTERIOR if f"{b} ({ext})" in pr]
        out[key] = round(min(found) / 100 * rate, 2) if found else None
    return out


_INSPECT_ALIAS = {"fiveseven": "five_seven", "galilar": "galil", "m4a1_silencer": "m4a1s", "m4a1": "m4a4",
                  "usp_silencer": "usp", "bayonet": "knife_bayonet", "knife_survival_bowie": "knife_bowie",
                  "knife_m9_bayonet": "knife_m9", "knife_gypsy_jackknife": "knife_navajo", "knife_widowmaker": "knife_talon"}


def inspect_clip(weapon):
    """Animación de inspeccionar del arma en primera persona (clip del grafo «viewmodel_inspects» del juego) en glTF:
    lleva el esqueleto de los brazos (viewmodel) y el del arma, con los mismos nombres de hueso que sus modelos."""
    import vpk
    pak = vpk.open(str(_vpk_path()))
    names = [_INSPECT_ALIAS.get(weapon, weapon), weapon, "knife_" + weapon]
    graph = next((f"animation/graphs/viewmodel/viewmodel_inspects.vnmgraph+{n}.vnmgraph_c" for n in names
                   if f"animation/graphs/viewmodel/viewmodel_inspects.vnmgraph+{n}.vnmgraph_c" in pak), None)
    if not graph:
        raise ValueError("el juego no tiene animación de inspeccionar para esta arma")
    f = CACHE / "inspeccion" / f"{_safe(weapon)}.json"
    stamp = _vpk_stamp()
    if f.is_file():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp and (CACHE / c["file"]).is_file():
                return c
        except (ValueError, KeyError):
            pass
    with _extras_lock:
        txt = _cli(["-i", str(_vpk_path()), "-f", graph, "-b", "DATA"], timeout=300)
    clips = re.findall(r"(animation/anims/viewmodel/\S+?\.vnmclip)", txt)
    clip = next((c for c in clips if re.search(r"/lookat\d*_[^/]*$", c) and not re.search(r"_(draw|transfix)", c)), None) \
        or next((c for c in clips if not re.search(r"_(draw|transfix)", c)), None)
    if not clip:
        raise RuntimeError("no encuentro el clip de inspeccionar")
    d = CACHE / "inspeccion" / _safe(weapon)
    with _extras_lock:
        _cli(["-i", str(_vpk_path()), "-f", clip + "_c", "-o", str(d), "--gltf_export_format", "gltf", "-q"], timeout=300)
    gl = [g for g in d.rglob("*.gltf")]
    if not gl:
        raise RuntimeError("no se pudo extraer la animación")
    c = {"stamp": stamp, "file": gl[0].relative_to(CACHE).as_posix(), "clip": clip}
    f.write_text(json.dumps(c), encoding="utf-8")
    return c


def arms_model(glove="glove_fullfinger"):
    """Brazos con guantes para la primera persona (malla «viewmodel» de los guantes del juego)."""
    glove = re.sub(r"[^a-z_]", "", glove) or "glove_fullfinger"
    d = CACHE / "brazos" / glove
    gl = [g for g in d.rglob(glove + ".gltf")] if d.exists() else []
    if not gl:
        with _extras_lock:
            _cli(["-i", str(_vpk_path()), "-f", f"agents/models/shared/arms/{glove}/{glove}.vmdl_c", "-o", str(d),
                  "--gltf_export_format", "gltf", "--gltf_export_materials", "-q"], timeout=300)
        gl = [g for g in d.rglob(glove + ".gltf")]
    if not gl:
        raise RuntimeError("No se pudieron extraer los brazos")
    return gl[0].relative_to(CACHE).as_posix()


def stattrak_model(knife=False):
    """glTF del módulo StatTrak del juego (el de los cuchillos es otro): la pantalla tiene 6 dígitos cuya UV elige
    el shader según el número (atlas de 16 casillas: 0 = vacío, 1–10 = dígitos)."""
    name = "stattrak_module_knife" if knife else "stattrak_module"
    d = CACHE / "stattrak" / name
    gl = [g for g in d.rglob(name + ".gltf")] if d.exists() else []
    if not gl:
        with _extras_lock:
            _cli(["-i", str(_vpk_path()), "-f", f"weapons/models/shared/stattrak/{name}.vmdl_c", "-o", str(d),
                  "--gltf_export_format", "gltf", "--gltf_export_materials", "-q"], timeout=300)
        gl = [g for g in d.rglob(name + ".gltf")]
    if not gl:
        raise RuntimeError("No se pudo extraer el módulo StatTrak")
    return gl[0].relative_to(CACHE).as_posix()


def sticker_material(sid, lang="es"):
    """Material de una pegatina tal como lo pinta CS2 (shader csgo_weapon_sticker): su textura de color, la máscara
    de efectos (R: donde va el holo/metal/purpurina, B: zona secundaria), el espectro de colores del holo y qué efectos
    lleva (holográfica, metálica, purpurina). Las texturas se extraen una vez y quedan en la caché."""
    it = next((x for x in extras_catalog(lang)["stickers"] if x["id"] == int(sid)), None)
    if not it:
        raise ValueError("pegatina desconocida")
    f = CACHE / "pegatinas" / f"v3-{int(sid)}.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    with _extras_lock:
        p = _mat_params(f"stickers/{it['mat']}.vmat")
    if p.get("shader") != "csgo_weapon_sticker.vfx":
        raise RuntimeError("material de pegatina desconocido")
    tx, ints, fl, vec = p["texture"], p["int"], p["float"], p["vector"]
    want = {k: tx.get(k) for k in ("g_tSticker0", "g_tSfxMaskSticker0", "g_tHoloSpectrumSticker0", "g_tNormalRoughnessSticker0",
                                   "g_tGlitterNormalSticker0", "g_tStickerScratches") if tx.get(k)}
    with _extras_lock:
        got = _decode_textures(list(want.values()), CACHE / "tex")
    rel = {k: got[v].relative_to(CACHE).as_posix() for k, v in want.items() if v in got}
    out = {"color": rel.get("g_tSticker0"), "mask": rel.get("g_tSfxMaskSticker0"), "spectrum": rel.get("g_tHoloSpectrumSticker0"),
           "normal": rel.get("g_tNormalRoughnessSticker0"),   # relieve (RG, octaédrico) y rugosidad (B)
           "holo": bool(ints.get("g_bHolographicSticker0")), "glitter": bool(ints.get("g_bGlitterSticker0")),
           "metal": bool(ints.get("g_bMetallicSticker0")), "paper": bool(ints.get("g_bPaperBackingSticker0")),
           "clampv": bool(ints.get("g_bClampSpectrumVSticker0")),
           "boost": float(p["float"].get("g_flSfxColorBoostSticker0") or 1),
           # purpurina (normales de los destellos), desgaste (arañazos y cómo se rasca), niveles de color y tinte
           "glitnrm": rel.get("g_tGlitterNormalSticker0"), "scratches": rel.get("g_tStickerScratches"),
           "foil": bool(ints.get("g_bFoilUsingGlitterMaskSticker0")), "selfillum": bool(ints.get("g_bSelfIllumSticker0")),
           "pbr": bool(ints.get("g_bAutomaticPBRColorFittingSticker0", 1)),
           "keeprough": bool(ints.get("g_bPreserveRoughnessSticker0")),
           "cboost": float(fl.get("g_flColorBoostSticker0") or 1), "glitscale": float(fl.get("g_flGlitterScaleSticker0") or 1),
           "scrw": float(fl.get("g_fWearScratchesSticker0", 1)),
           "tint": (vec.get("g_vColorTintSticker0") or [1, 1, 1])[:3],
           "wbias": (vec.get("g_vWearBiasSticker0") or [1, 1])[:2]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out), encoding="utf-8")
    return out


def sticker_markup(weapon, lang="es"):
    """Ranuras de pegatina del modelo del arma (StickerMarkup del .vmdl): por malla (HD o antigua) su «Scale», que fija
    el tamaño de las pegatinas en el juego (1/Scale del espacio de textura del arma), su posición y su giro."""
    w = next((x for x in catalog(lang)["weapons"] if x["id"] == weapon), None)
    if not w:
        raise ValueError("arma desconocida")
    f = CACHE / "marcas" / f"v3-{_safe(weapon)}.json"
    stamp = _vpk_stamp()
    if f.is_file():
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("stamp") == stamp:
                return c
        except ValueError:
            pass
    with _extras_lock:
        out = _cli(["-i", str(_vpk_path()), "-f", w["model"] + "_c", "-b", "DATA"])
    i = out.find("StickerMarkup")
    txt = out[i:out.find("AttachmentCameraData", i) if "AttachmentCameraData" in out[i:] else len(out)] if i >= 0 else ""
    slots = []
    for blk in re.split(r"\n\t\t\{", txt)[1:]:
        head = blk.split("Polygons")[0]
        g = lambda k: (re.search(r"(?:^|\n)\s*" + k + r" = ([^\n]+)", head) or [None, None])[1]
        sc = g("Scale")
        if not sc or (g("Deprecated") or "").strip() == "true":
            continue
        off = re.findall(r"-?[\d.]+(?:e-?\d+)?", g("Offset") or "")
        slots.append({"mesh": (g("Mesh") or "").strip('" '), "legacy": (g("LegacyModel") or "").strip() == "true",
                      "index": int(g("Index") or len(slots)),
                      "scale": float(sc), "rot": float(g("Rotation") or 0), "offset": [float(x) for x in off[:2]],
                      "id": (g("SpecialIdentifier") or "").strip('" ')})
    c = {"stamp": stamp, "weapon": weapon, "slots": slots}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c), encoding="utf-8")
    return c
