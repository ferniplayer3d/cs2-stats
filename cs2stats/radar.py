"""Radares de los mapas sacados de tu propia instalación de CS2 (sin internet).

Lee pak01_dir.vpk, decodifica panorama/images/overheadmaps/<mapa>_radar_psd.vtex_c
(formato de textura de Source 2) a PNG, y lee resource/overviews/<mapa>.txt para
convertir coordenadas del juego a píxeles del radar.
"""
import re
import struct
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .config import DATA_DIR, cs2_game_dir

RADAR_DIR = DATA_DIR / "radars"
RADAR_DIR.mkdir(exist_ok=True)

# Formatos de textura (enum VTexFormat de Source 2)
FMT_DXT1, FMT_DXT5, FMT_RGBA8888, FMT_BC7, FMT_BGRA8888 = 1, 2, 4, 20, 28
EXTRA_COMPRESSED_MIP_SIZE = 4


@lru_cache(maxsize=1)
def _vpk():
    import vpk
    d = cs2_game_dir()
    if not d:
        raise FileNotFoundError("No encuentro la carpeta de CS2")
    return vpk.open(str(d / "pak01_dir.vpk"))


def _read(path):
    return _vpk().get_file(path).read()


ICON_DIR = DATA_DIR / "icons"
ICON_ALIAS = {"molotov": "inferno", "incgrenade": "inferno", "knifegg": "knife", "world": "world"}


def weapon_icon(name, alias=True):
    """SVG del icono del arma tal cual lo usa CS2 (panorama/images/icons/equipment).
    alias=False: el icono propio del objeto (la granada molotov, no el fuego de las muertes)."""
    ICON_DIR.mkdir(exist_ok=True)
    out = ICON_DIR / (f"{name}.svg" if alias else f"{name}.item.svg")
    if out.exists():
        return out.read_bytes()
    for cand in (ICON_ALIAS.get(name, name) if alias else name, "knife" if "knife" in name or "bayonet" in name else None):
        if not cand:
            continue
        try:
            data = _read(f"panorama/images/icons/equipment/{cand}.vsvg_c")
        except Exception:
            continue
        i, j = data.find(b"<svg"), data.rfind(b"</svg>")
        if i >= 0 and j > i:
            svg = data[i:j + 6]
            out.write_bytes(svg)
            return svg
    return None


def decode_vtex(data):
    header_size, _hver, _ver, block_off, block_count = struct.unpack_from("<IHHII", data, 0)
    base = 8 + block_off
    d = None
    for i in range(block_count):
        o = base + i * 12
        if data[o:o + 4] == b"DATA":
            rel, _size = struct.unpack_from("<II", data, o + 4)
            d = o + 4 + rel
    if d is None:
        raise ValueError("vtex sin bloque DATA")
    (_v, _flags) = struct.unpack_from("<HH", data, d)
    width, height, depth, fmt, mips = struct.unpack_from("<HHHBB", data, d + 20)
    extra_rel_pos = d + 32
    extra_off, extra_count = struct.unpack_from("<II", data, extra_rel_pos)
    mip_sizes = None
    p = extra_rel_pos + extra_off
    for _ in range(extra_count):
        etype, eoff, esize = struct.unpack_from("<III", data, p)
        if etype == EXTRA_COMPRESSED_MIP_SIZE:
            q = p + 4 + eoff
            _a, compressed, count = struct.unpack_from("<IIi", data, q)
            if compressed:
                mip_sizes = list(struct.unpack_from(f"<{count}i", data, q + 12))
        p += 12

    bpp = {FMT_BGRA8888: 4, FMT_RGBA8888: 4}.get(fmt)
    bcn = {FMT_DXT1: (1, 8), FMT_DXT5: (3, 16), FMT_BC7: (7, 16)}.get(fmt)   # comprimidas por bloques de 4×4
    if not bpp and not bcn:
        raise ValueError(f"Formato de textura {fmt} no soportado")

    def size_of(w, h):
        if bcn:
            return ((w + 3) // 4) * ((h + 3) // 4) * bcn[1] * max(1, depth)
        return w * h * bpp * max(1, depth)
    # Los mips se guardan del más pequeño al más grande; nos quedamos con el último (el mayor)
    pos = header_size
    raw = None
    for level in range(mips - 1, -1, -1):
        w, h = max(1, width >> level), max(1, height >> level)
        expected = size_of(w, h)
        if mip_sizes:
            chunk = data[pos:pos + mip_sizes[level]]
            pos += mip_sizes[level]
            if len(chunk) != expected:
                import lz4.block
                chunk = lz4.block.decompress(chunk, uncompressed_size=expected)
        else:
            chunk = data[pos:pos + expected]
            pos += expected
        raw = chunk
    if bcn:
        return Image.frombytes("RGBA", (width, height), bytes(raw), "bcn", bcn[0])
    mode = "BGRA" if fmt == FMT_BGRA8888 else "RGBA"
    return Image.frombuffer("RGBA", (width, height), raw, "raw", mode, 0, 1)


def overview(map_name):
    """Coordenadas del radar: pos_x, pos_y (esquina superior izquierda) y scale."""
    try:
        txt = _read(f"resource/overviews/{map_name}.txt").decode("utf-8", "ignore")
    except KeyError:
        return None
    vals = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', txt))
    ov = {"pos_x": float(vals["pos_x"]), "pos_y": float(vals["pos_y"]), "scale": float(vals["scale"])}
    # Mapas de dos pisos (Nuke, Vertigo): por debajo de esta altura se usa el radar inferior
    if "verticalsections" in txt.lower():
        m = re.search(r'"lower"[^{]*\{([^}]*)\}', txt, re.S)
        if m:
            lv = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', m.group(1)))
            if "AltitudeMax" in lv:
                ov["lower_max_z"] = float(lv["AltitudeMax"])
    return ov


def radar_png(map_name, layer=""):
    """Ruta del PNG del radar (se genera y cachea la primera vez)."""
    suffix = f"_{layer}" if layer else ""
    out = RADAR_DIR / f"{map_name}{suffix}.png"
    if out.exists():
        return out
    names = [f"panorama/images/overheadmaps/{map_name}{suffix}_radar_psd.vtex_c",
             f"panorama/images/overheadmaps/{map_name}{suffix}_radar_tga.vtex_c"]
    for n in names:
        try:
            img = decode_vtex(_read(n))
        except KeyError:
            continue
        img.save(out)
        return out
    return None


def to_pixel(ov, x, y, size=1024):
    """Coordenadas del juego -> píxel del radar (0..size)."""
    px = (x - ov["pos_x"]) / ov["scale"]
    py = (ov["pos_y"] - y) / ov["scale"]
    return px * size / 1024, py * size / 1024
