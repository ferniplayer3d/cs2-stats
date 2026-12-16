"""Callouts: las zonas de cada mapa con el nombre que usan los jugadores (Larga A, Pit, Corta...).

De dónde salen: del propio mapa de CS2. Cada zona es una entidad env_cs_place (un volumen con un nombre,
el mismo que el juego guarda en last_place_name y enseña en el radar). `python -m cs2stats.callouts` las lee
de tu instalación con Source 2 Viewer (solo lectura) y guarda su contorno en píxeles del radar en
static/callouts/<mapa>.json, que va con la app. Aquí están además los nombres en español e inglés y la
búsqueda de la zona de un punto (para la Replay, el análisis y los lineups).
"""
import json
import math
import re
import struct
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "static" / "callouts"
VERSION = 1

# Mapas con zonas (los de Arms Race no tienen callouts que se usen)
# (de_debris, de_poseidon y de_eldorado tienen zonas pero CS2 no trae su radar: no se pueden situar)
MAPS = ["de_ancient", "de_anubis", "de_dust2", "de_inferno", "de_mirage", "de_nuke", "de_overpass", "de_train",
        "de_vertigo", "de_cache", "de_cbble", "cs_office", "cs_italy"]


# ---------------------------------------------------------------- extracción (solo al generar los datos)
def _blocks(text):
    """Entidades del .vents descompilado: lista de {clave: valor} (cadenas, números, vectores)."""
    out = []
    for chunk in re.split(r"^====\d+====\s*$", text, flags=re.M):
        ent = {}
        for line in chunk.splitlines():
            m = re.match(r"^(\w+)\s+(.*)$", line.strip())
            if not m:
                continue
            k, v = m.group(1), m.group(2).strip()
            if v.startswith("["):
                try:
                    v = [float(x) for x in re.split(r"[,\s]+", v.strip("[] ")) if x]
                except ValueError:
                    pass
            elif v.startswith('resource_name:"'):
                v = v[len('resource_name:"'):-1]
            elif v.startswith('"') and v.endswith('"'):
                v = v[1:-1]
            if isinstance(v, str) and re.fullmatch(r"-?[\d.]+(?:e-?\d+)?(?: -?[\d.]+(?:e-?\d+)?){2}", v):
                v = [float(x) for x in v.split()]          # mapas antiguos: «x y z» sin corchetes
            if k == "model" and isinstance(v, str):
                v = re.sub(r"\\+", "/", v)                # y rutas con barras invertidas
            ent[k] = v
        if ent:
            out.append(ent)
    return out


def _floats3(hexblob):
    raw = bytes.fromhex(re.sub(r"[^0-9A-Fa-f]", "", hexblob))
    n = len(raw) // 12
    return [struct.unpack_from("<3f", raw, i * 12) for i in range(n)]


def _phys(text):
    """Volcado del bloque PHYS de varios modelos: {ruta .vmdl: [[(x, y, z), ...] por casco o malla]}."""
    out = {}
    for part in re.split(r"^\[\d+/\d+\] ", text, flags=re.M)[1:]:
        path = part.split("\n", 1)[0].strip()
        shapes = [_floats3(m) for m in re.findall(r"m_VertexPositions\s*=\s*#\[([^\]]*)\]", part)]
        # Mallas (raras en estos volúmenes): sus vértices van en m_Vertices dentro de m_meshes
        mesh = re.search(r"m_meshes\s*=\s*\[(.*?)\n\t{4}\]", part, re.S)
        if mesh:
            shapes += [_floats3(m) for m in re.findall(r"m_Vertices\s*=\s*#\[([^\]]*)\]", mesh.group(1))]
        out[path.removesuffix("_c")] = [s for s in shapes if len(s) >= 3]
    return out


def _rot(p, ang, scl):
    """Punto local del volumen → mundo (sin el origen): escala y giro pitch, yaw, roll de Source."""
    x, y, z = p[0] * scl[0], p[1] * scl[1], p[2] * scl[2]
    pitch, yaw, roll = (math.radians(a) for a in ang)
    if roll:
        y, z = y * math.cos(roll) - z * math.sin(roll), y * math.sin(roll) + z * math.cos(roll)
    if pitch:
        x, z = x * math.cos(pitch) + z * math.sin(pitch), -x * math.sin(pitch) + z * math.cos(pitch)
    if yaw:
        x, y = x * math.cos(yaw) - y * math.sin(yaw), x * math.sin(yaw) + y * math.cos(yaw)
    return x, y, z


def _hull2d(pts):
    """Envolvente convexa en el plano (cadena monótona)."""
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _area(poly):
    return abs(sum(poly[i][0] * poly[i - 1][1] - poly[i - 1][0] * poly[i][1] for i in range(len(poly)))) / 2


def _centroid(poly):
    a = cx = cy = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i - 1]
        x1, y1 = poly[i]
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-9:
        return sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
    return cx / (3 * a), cy / (3 * a)


def inside(poly, x, y):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def extract(map_name, cli, game_dir):
    """Zonas de un mapa leídas de su VPK: {"map", "zones": [{"id", "polys" (px), "z", "lvl", "label"}]}."""
    from . import radar
    vpk_path = Path(game_dir) / "maps" / f"{map_name}.vpk"
    if not vpk_path.is_file():
        return None
    ov = radar.overview(map_name)
    if not ov:
        return None
    nw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([cli, "-i", str(vpk_path), "-f", f"maps/{map_name}/entities/", "-e", "vents_c", "-d", "-o", tmp],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **nw)
        ents = []
        for f in Path(tmp).rglob("*.vents"):
            ents += _blocks(f.read_text(encoding="utf-8", errors="replace"))
    places = [e for e in ents if e.get("classname") == "env_cs_place" and e.get("place_name") and e.get("model")]
    if not places:
        return None
    dump = subprocess.run([cli, "-i", str(vpk_path), "-f", f"maps/{map_name}/entities/", "-e", "vmdl_c", "-b", "PHYS"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **nw).stdout
    shapes = _phys(dump)

    def px(x, y):
        return round((x - ov["pos_x"]) / ov["scale"], 1), round((ov["pos_y"] - y) / ov["scale"], 1)

    lower = ov.get("lower_max_z")
    zones = {}
    for order, e in enumerate(places):
        org = e.get("origin") if isinstance(e.get("origin"), list) and len(e["origin"]) == 3 else [0, 0, 0]
        ang = e.get("angles") if isinstance(e.get("angles"), list) else [0, 0, 0]
        scl = e.get("scales") if isinstance(e.get("scales"), list) else [1, 1, 1]
        for pts in shapes.get(e["model"], []):
            w = [tuple(a + b for a, b in zip(org, _rot(p, ang, scl))) for p in pts]
            hull = _hull2d([px(x, y) for x, y, _z in w])
            if len(hull) < 3 or _area(hull) < 4:
                continue
            z0, z1 = min(p[2] for p in w), max(p[2] for p in w)
            lvl = "lower" if lower is not None and (z0 + z1) / 2 < lower else ""
            zones.setdefault((e["place_name"], lvl), []).append((hull, z0, z1, order))
    out = []
    for (pid, lvl), parts in sorted(zones.items()):
        polys = [h for h, *_r in parts]
        big = max(polys, key=_area)
        tot = sum(_area(p) for p in polys)
        cx = sum(_centroid(p)[0] * _area(p) for p in polys) / tot
        cy = sum(_centroid(p)[1] * _area(p) for p in polys) / tot
        if not any(inside(p, cx, cy) for p in polys):      # zona en L o partida: la etiqueta en su trozo grande
            cx, cy = _centroid(big)
        out.append({"id": pid, "lvl": lvl, "polys": [[list(p) for p in h] for h in polys],
                    "pz": [[round(a), round(b)] for _h, a, b, _o in parts],      # altura de cada trozo
                    "po": [o for *_r, o in parts],                               # orden en el mapa
                    "label": [round(cx, 1), round(cy, 1)], "area": round(tot)})
    return {"map": map_name, "v": VERSION, "zones": out}


def build_all(maps=None):
    """Regenera static/callouts/ desde tu CS2 (hace falta Source 2 Viewer CLI, el mismo del Visor 3D)."""
    from .config import cs2_game_dir
    from .visor3d import cli_path
    cli, game = cli_path(), cs2_game_dir()
    if not cli or not game:
        raise SystemExit("Falta Source 2 Viewer CLI o la carpeta de CS2")
    DATA.mkdir(parents=True, exist_ok=True)
    done = {}
    for m in maps or MAPS:
        d = extract(m, str(cli), game)
        if not d:
            print(f"{m}: sin zonas")
            continue
        (DATA / f"{m}.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        done[m] = len({z["id"] for z in d["zones"]})
        print(f"{m}: {done[m]} zonas")
    return done


if __name__ == "__main__":
    build_all(sys.argv[1:] or None)


# ---------------------------------------------------------------- nombres (los que usan los jugadores)
# (español, inglés). En español se usa lo que se dice en partida: muchos callouts se quedan en inglés
# (Pit, Heaven, Banana...) y otros se traducen (larga, corta, túneles, ventana...).
COMMON = {
    "BombsiteA": ("Sitio A", "A Site"), "BombsiteB": ("Sitio B", "B Site"), "BombsiteC": ("Sitio C", "C Site"),
    "CTSpawn": ("Spawn CT", "CT Spawn"), "TSpawn": ("Spawn T", "T Spawn"),
    "Middle": ("Mid", "Mid"), "Mid": ("Mid", "Mid"), "TopofMid": ("Top mid", "Top Mid"), "LowerMid": ("Mid bajo", "Lower Mid"),
    "Connector": ("Conector", "Connector"), "Ladder": ("Escalera", "Ladder"), "Stairs": ("Escaleras", "Stairs"),
    "Tunnels": ("Túneles", "Tunnels"), "Tunnel": ("Túnel", "Tunnel"), "Water": ("Agua", "Water"),
    "Heaven": ("Heaven", "Heaven"), "Hell": ("Hell", "Hell"), "Pit": ("Pit", "Pit"), "Catwalk": ("Catwalk", "Catwalk"),
    "SnipersNest": ("Nido de AWP", "Sniper's Nest"), "Alley": ("Callejón", "Alley"),
    "BackAlley": ("Callejón trasero", "Back Alley"), "SideAlley": ("Callejón lateral", "Side Alley"),
    "Apartments": ("Apartamentos", "Apartments"), "Apartment": ("Apartamento", "Apartment"),
    "Balcony": ("Balcón", "Balcony"), "Bridge": ("Puente", "Bridge"), "Ramp": ("Rampa", "Ramp"),
    "ARamp": ("Rampa A", "A Ramp"), "TRamp": ("Rampa T", "T Ramp"), "Garage": ("Garaje", "Garage"),
    "House": ("Casa", "House"), "Kitchen": ("Cocina", "Kitchen"), "Library": ("Biblioteca", "Library"),
    "Ruins": ("Ruinas", "Ruins"), "Underpass": ("Underpass", "Underpass"), "Upstairs": ("Arriba", "Upstairs"),
    "Downstairs": ("Abajo", "Downstairs"), "BackofA": ("Detrás de A", "Back of A"), "BackofB": ("Detrás de B", "Back of B"),
    "UnderA": ("Bajo A", "Under A"), "Outside": ("Fuera", "Outside"), "Lobby": ("Lobby", "Lobby"),
    "Truck": ("Camión", "Truck"), "Vents": ("Conductos", "Vents"), "Window": ("Ventana", "Window"),
    "Fountain": ("Fuente", "Fountain"), "Canal": ("Canal", "Canal"), "Walkway": ("Pasarela", "Walkway"),
    "Playground": ("Parque infantil", "Playground"), "Construction": ("Obras", "Construction"),
    "StorageRoom": ("Almacén", "Storage Room"), "Restroom": ("Baños", "Restroom"), "Bathroom": ("Baños", "Bathroom"),
    "Elevator": ("Ascensor", "Elevator"), "Crane": ("Grúa", "Crane"), "Scaffolding": ("Andamio", "Scaffolding"),
    "Side": ("Lateral", "Side"), "Squeaky": ("Squeaky", "Squeaky"), "Secret": ("Secret", "Secret"), "Main": ("Main", "Main"),
    "LongA": ("Larga A", "Long A"), "OutsideLong": ("Fuera de larga", "Outside Long"), "MidDoors": ("Puertas de mid", "Mid Doors"),
    "SideHall": ("Pasillo lateral", "Side Hall"), "MainHall": ("Pasillo principal", "Main Hall"), "Courtyard": ("Patio", "Courtyard"),
    "Quad": ("Quad", "Quad"), "Deck": ("Terraza", "Deck"), "Rafters": ("Vigas", "Rafters"), "Roof": ("Tejado", "Roof"),
    "Boost": ("Boost", "Boost"), "Market": ("Mercado", "Market"), "TStairs": ("Escaleras T", "T Stairs"),
    "TSideUpper": ("T arriba", "T Upper"), "TSideLower": ("T abajo", "T Lower"), "CTSideUpper": ("CT arriba", "CT Upper"),
    "TunnelStairs": ("Escaleras del túnel", "Tunnel Stairs"), "LowerTunnel": ("Túnel bajo", "Lower Tunnel"),
    "UpperTunnel": ("Túnel alto", "Upper Tunnel"), "PalaceInterior": ("Palacio", "Palace"),
}
PER_MAP = {
    "de_dust2": {
        "Catwalk": ("Corta", "Short A"), "ShortStairs": ("Escaleras de corta", "Short Stairs"),
        "LongDoors": ("Puertas de larga", "Long Doors"), "Side": ("Side pit", "Side Pit"),
        "ExtendedA": ("A extendida", "Extended A"), "Hole": ("Agujero", "Hole"), "BDoors": ("Puertas de B", "B Doors"),
        "UpperTunnel": ("Túneles altos", "Upper Tunnels"), "LowerTunnel": ("Túneles bajos", "Lower Tunnels"),
        "TunnelStairs": ("Escaleras de túneles", "Tunnel Stairs"), "OutsideTunnel": ("Fuera de túneles", "Outside Tunnels"),
    },
    "de_mirage": {
        "SnipersNest": ("Ventana", "Window"), "Catwalk": ("Corta", "Short"), "Ladder": ("Escalera de mid", "Ladder Room"),
        "Shop": ("Market", "Market"), "PalaceAlley": ("Callejón de palacio", "Palace Alley"), "TRamp": ("Rampa A", "A Ramp"),
        "Scaffolding": ("Andamio", "Scaffold"), "Jungle": ("Jungla", "Jungle"), "House": ("Casa T", "T House"),
    },
    "de_inferno": {
        "Banana": ("Banana", "Banana"), "Arch": ("Arco", "Arch"), "SecondMid": ("Segundo mid", "Second Mid"),
        "BackAlley": ("Callejón", "Alley"),
    },
    "de_nuke": {
        "Admin": ("Admin", "Admin"), "Control": ("Control", "Control"), "Decon": ("Decon", "Decon"), "Hut": ("Hut", "Hut"),
        "HutRoof": ("Tejado de hut", "Hut Roof"), "LockerRoom": ("Vestuarios", "Locker Room"), "Mini": ("Mini", "Mini"),
        "Observation": ("Observación", "Observation"), "Silo": ("Silo", "Silo"), "Trophy": ("Trofeo", "Trophy"),
        "Rafters": ("Rafters", "Rafters"),
        "Vending": ("Máquinas", "Vending"), "Secret": ("Secret", "Secret"), "Outside": ("Fuera", "Outside"),
        "Tunnels": ("Túneles", "Tunnels"),
    },
    "de_ancient": {
        "MainHall": ("Main A", "A Main"), "SideHall": ("Donut", "Donut"), "SideEntrance": ("Cueva", "Cave"),
        "Ramp": ("Rampa B", "B Ramp"), "Outside": ("Fuera", "Outside"), "House": ("Casa", "House"), "Water": ("Agua", "Water"),
    },
    "de_anubis": {
        "Bricks": ("Ladrillos", "Bricks"), "Street": ("Calle", "Street"), "OutsideLong": ("Fuera de larga", "Outside Long"),
        "Main": ("Main", "Main"), "Walkway": ("Pasarela", "Walkway"),
    },
    "de_overpass": {
        "LowerPark": ("Parque bajo", "Lower Park"), "UpperPark": ("Parque alto", "Upper Park"), "Pipe": ("Tubería", "Pipe"),
        "Tunnels": ("Túneles", "Tunnels"), "Water": ("Agua", "Water"),
    },
    "de_train": {
        "Dumpster": ("Contenedor", "Dumpster"), "ElectricalBox": ("Caja eléctrica", "E-Box"), "Entrance": ("Entrada", "Entrance"),
        "Ivy": ("Ivy", "Ivy"), "LongDog": ("Long dog", "Long Dog"), "TMain": ("Main T", "T Main"),
    },
    "de_vertigo": {
        "APlatform": ("Plataforma A", "A Platform"), "BPlatform": ("Plataforma B", "B Platform"),
        "BackDoor": ("Puerta trasera", "Back Door"), "LadderBottom": ("Escalera (abajo)", "Ladder Bottom"),
        "LadderTop": ("Escalera (arriba)", "Ladder Top"), "TCorridorUp": ("Pasillo T", "T Corridor"),
    },
    "de_cache": {
        "ABoost": ("Boost de A", "A Boost"), "AHalls": ("Pasillos de A", "A Halls"), "AMain": ("Main A", "A Main"),
        "AStairs": ("Escaleras de A", "A Stairs"), "BHalls": ("Pasillos de B", "B Halls"), "BMain": ("Main B", "B Main"),
        "BackHall": ("Pasillo trasero", "Back Hall"), "Bear": ("Bear", "Bear"), "BusStop": ("Parada de bus", "Bus Stop"),
        "CTLane": ("Carril CT", "CT Lane"), "Checkers": ("Checkers", "Checkers"), "Corner": ("Esquina", "Corner"),
        "Cubby": ("Cubby", "Cubby"), "ElectricalBox": ("Caja eléctrica", "E-Box"), "ForkLift": ("Carretilla", "Forklift"),
        "Headshot": ("Headshot", "Headshot"), "Highway": ("Highway", "Highway"), "Lockers": ("Taquillas", "Lockers"),
        "MidRoof": ("Tejado de mid", "Mid Roof"), "OutsideA": ("Fuera de A", "Outside A"), "OutsideB": ("Fuera de B", "Outside B"),
        "Red": ("Red", "Red"), "Sandbags": ("Sacos", "Sandbags"), "SunRoom": ("Sunroom", "Sunroom"),
        "TTruck": ("Camión T", "T Truck"), "TYard": ("Patio T", "T Yard"), "Toxic": ("Toxic", "Toxic"),
        "TreeRoom": ("Sala del árbol", "Tree Room"), "Useless": ("Useless", "Useless"),
    },
    "de_cbble": {
        "BHalls": ("Pasillos de B", "B Halls"), "BMain": ("Main B", "B Main"), "BPlatform": ("Plataforma B", "B Platform"),
        "Crypt": ("Cripta", "Crypt"), "Drop": ("Drop", "Drop"), "Tower": ("Torre", "Tower"),
    },
    "cs_office": {
        "BackCourtyard": ("Patio trasero", "Back Courtyard"), "BackWay": ("Camino trasero", "Back Way"),
        "ConferenceRoom": ("Sala de reuniones", "Conference Room"), "FrontCourtyard": ("Patio delantero", "Front Courtyard"),
        "Office": ("Oficina", "Office"), "SideYard": ("Patio lateral", "Side Yard"), "Stairwell": ("Escaleras", "Stairwell"),
        "SideAlley": ("Callejón", "Side Alley"),
    },
    "cs_italy": {
        "FrontDoor": ("Puerta principal", "Front Door"), "LeftAlley": ("Callejón izquierdo", "Left Alley"),
        "RightAlley": ("Callejón derecho", "Right Alley"), "LongHall": ("Pasillo largo", "Long Hall"),
        "WineCellar": ("Bodega", "Wine Cellar"),
    },
}
# Grupos para ordenar la lista: sitios y spawns primero
KEY_PLACES = ("BombsiteA", "BombsiteB", "BombsiteC", "CTSpawn", "TSpawn")


def _split(p):
    p = re.sub(r"(?<=[a-z])of(?=[A-Z])", "Of", p)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", p)
    return re.sub(r"\b(Of|The|To)\b", lambda m: m.group(1).lower(), s)


def names(map_name, pid):
    """(español, inglés) del callout; si no está en las tablas, el nombre del juego separado en palabras."""
    n = PER_MAP.get(map_name, {}).get(pid) or COMMON.get(pid)
    return n or (_split(pid), _split(pid))


def lang_pref():
    """Idioma de los callouts: el que se elige en la pestaña Mapas (cs2fp.callouts) o, si está en «auto», el de la app."""
    try:
        from . import db, i18n
        v = json.loads(db.get_setting("ui_prefs") or "{}").get("cs2fp.callouts")
        return v if v in ("es", "en") else i18n.lang()
    except Exception:
        return "es"


def name(map_name, pid, lang=None):
    if not pid:
        return ""
    es, en = names(map_name, pid)
    return en if (lang or lang_pref()) == "en" else es


# ---------------------------------------------------------------- consultas
@lru_cache(maxsize=32)
def load(map_name):
    f = DATA / f"{map_name}.json"
    if not re.fullmatch(r"\w+", map_name or "") or not f.is_file():
        return None
    d = json.loads(f.read_text(encoding="utf-8"))
    parts = []                                 # cada trozo: (zona, piso, contorno, caja, área, z0, z1)
    for z in d["zones"]:
        for k, h in enumerate(z["polys"]):
            bb = (min(q[0] for q in h), min(q[1] for q in h), max(q[0] for q in h), max(q[1] for q in h))
            z0, z1 = (z.get("pz") or [[None, None]] * len(z["polys"]))[k]
            parts.append((z["id"], z["lvl"], h, bb, abs(_area(h)), z0, z1))
    d["parts"] = parts
    return d


def available():
    """Mapas con callouts: [{map, n}] (n = zonas distintas)."""
    out = []
    for m in MAPS:
        d = load(m)
        if d:
            out.append({"map": m, "n": len({z["id"] for z in d["zones"]})})
    return out


def zone_at(map_name, x, y, lvl="", z=None):
    """Callout (id del juego) en un punto del radar (píxeles 0..1024). Con la altura del jugador se descartan
    los volúmenes de otra planta y, entre varios, gana el trozo más pequeño (el más concreto). Sin altura,
    el de suelo más bajo (donde suele estar la gente: así el spawn CT de Dust2 no sale como «A extendida»,
    que está encima). Si el punto no cae dentro de ninguno, el más cercano a menos de 40 px.
    Frente a lo que marca el propio juego en demos de pros acierta ~91 % sin altura y ~93 % con ella."""
    d = load(map_name)
    if not d or x is None or y is None:
        return None
    lvl = "lower" if lvl in ("lower", 1, True) else ""
    hits = [t for t in d["parts"] if t[1] == lvl and t[3][0] <= x <= t[3][2] and t[3][1] <= y <= t[3][3] and inside(t[2], x, y)]
    if z is not None:
        hz = [t for t in hits if t[5] is None or t[5] - 64 <= z <= t[6] + 16]
        if hz:
            return min(hz, key=lambda t: t[4])[0]
    if hits:
        return min(hits, key=lambda t: (t[5] if t[5] is not None else 0, t[4]))[0]
    near, dmin = None, 40 ** 2
    for t in d["parts"]:
        if t[1] != lvl:
            continue
        bb = t[3]
        dx, dy = max(bb[0] - x, 0, x - bb[2]), max(bb[1] - y, 0, y - bb[3])
        if dx * dx + dy * dy < dmin:
            near, dmin = t[0], dx * dx + dy * dy
    return near


def info(map_name):
    """Para la app: zonas con sus nombres en los dos idiomas, sus contornos y en qué piso están."""
    d = load(map_name)
    if not d:
        return None
    zones = []
    for z in d["zones"]:
        es, en = names(map_name, z["id"])
        zones.append({"id": z["id"], "es": es, "en": en, "lvl": z["lvl"], "polys": z["polys"], "label": z["label"],
                      "floor": [a for a, _b in z.get("pz") or [[0, 0]] * len(z["polys"])],
                      "area": z["area"], "key": z["id"] in KEY_PLACES})
    layers = sorted({z["lvl"] for z in zones})
    return {"map": map_name, "layers": layers, "zones": zones}


def stats(map_name):
    """Tus kills y muertes en cada callout del mapa, sumando todas tus demos analizadas (por lado)."""
    from collections import defaultdict
    from .extras import _demo_matches
    out = defaultdict(lambda: {"k": 0, "d": 0, "kT": 0, "dT": 0, "kCT": 0, "dCT": 0})
    ms = _demo_matches("status='finished' AND map=?", [map_name]) if load(map_name) else []
    for m in ms:
        me = m["my_steamid"]
        for k in m["data"].get("kills", []):
            if k.get("tk"):
                continue
            if k.get("v") == me and k.get("vx") is not None:
                pid, kind, side = zone_at(map_name, k["vx"], k["vy"], k.get("vl", "")), "d", k.get("vs")
            elif k.get("a") == me and k.get("ax") is not None:
                pid, kind, side = zone_at(map_name, k["ax"], k["ay"], k.get("al", "")), "k", k.get("as_")
            else:
                continue
            if pid:
                out[pid][kind] += 1
                if side in ("T", "CT"):
                    out[pid][kind + side] += 1
    return {"map": map_name, "matches": len(ms), "zones": out}
