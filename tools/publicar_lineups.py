"""Prepara las capturas de los lineups para subirlas a la release «lineups» del repositorio (ver
cs2stats/lineupspack.py).

Uso:  .venv\\Scripts\\python.exe tools\\publicar_lineups.py [--origen data\\lineups]

- Pasa cada captura (data\\lineups\\<mapa>\\<id>_zoom.jpg / _wide.jpg) a WebP de 1600 px de ancho, calidad 75
  (la mitad que el JPEG a 1080p y se ve igual en la ficha). Las ya convertidas se reutilizan (publicar\\lineups\\webp).
- Hace un zip por mapa, siempre igual para las mismas capturas (mismo orden y fecha): así su SHA-256 solo
  cambia si cambian las capturas.
- Escribe lineups.json firmado con data\\firma_actualizaciones.key (la clave de las actualizaciones).
- Deja en publicar\\lineups\\subir\\ solo lo que hay que subir: el índice y los zips de los mapas que cambian
  respecto al índice publicado la última vez (publicar\\lineups\\lineups.json).

Luego (GitHub CLI con la sesión iniciada), desde publicar\\lineups\\subir:
  la primera vez:  gh release create lineups --repo <REPO> --prerelease --title "Capturas de lineups" --notes "..."
  y siempre:       gh release upload lineups --repo <REPO> --clobber <archivos>
La release va como pre-release para que nunca sea la «última versión» que mira el actualizador.
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cs2stats import ed25519, version  # noqa: E402
from cs2stats.lineupspack import NAME_RE, verify_index  # noqa: E402

KEY = ROOT / "data" / "firma_actualizaciones.key"
OUT = ROOT / "publicar" / "lineups"
WIDTH, QUALITY = 1600, 75
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def to_webp(src, dst):
    from PIL import Image
    if dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail((WIDTH, WIDTH))
        tmp = dst.with_suffix(".tmp")
        im.save(tmp, "WEBP", quality=QUALITY, method=6)
    tmp.replace(dst)
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--origen", default=str(ROOT / "data" / "lineups"), help="carpeta con las capturas por mapa")
    ap.add_argument("--clave", default=str(KEY), help="clave de firma")
    a = ap.parse_args()
    src_root, key = Path(a.origen), Path(a.clave)
    if not key.is_file():
        sys.exit(f"No encuentro la clave de firma {key}")
    secret = key.read_bytes()
    if ed25519.public_key(secret).hex() != version.PUBLIC_KEY:
        sys.exit("La clave de firma no corresponde a PUBLIC_KEY de version.py")

    prev = {}
    if (OUT / "lineups.json").is_file():
        prev = verify_index((OUT / "lineups.json").read_bytes())
    webp_root, zips = OUT / "webp", OUT / "zips"
    maps = {}
    for d in sorted(p for p in src_root.iterdir() if p.is_dir()):
        mp = d.name
        files = sorted(f for f in d.glob("*.jpg") if NAME_RE.match(f.stem + ".webp"))
        if not files:
            continue
        with ThreadPoolExecutor(8) as ex:
            webps = list(ex.map(lambda f: to_webp(f, webp_root / mp / (f.stem + ".webp")), files))
        zips.mkdir(parents=True, exist_ok=True)
        zp = zips / f"lineups-{mp}.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as z:     # WebP ya va comprimido
            for w in sorted(webps):
                zi = zipfile.ZipInfo(f"{mp}/{w.name}", ZIP_DATE)
                z.writestr(zi, w.read_bytes())
        maps[mp] = {"file": zp.name, "sha256": sha256(zp), "size": zp.stat().st_size, "n": len(files) // 2}
        print(f"{mp:12} {len(files):5} capturas -> {zp.stat().st_size / 2**20:7.1f} MB")

    datos = {"v": int(prev.get("v", 0)) + 1, "maps": maps}
    changed = [m for m in maps if prev.get("maps", {}).get(m, {}).get("sha256") != maps[m]["sha256"]]
    if not changed and set(prev.get("maps", {})) == set(maps):
        print("Nada nuevo: las capturas son las mismas que en el índice publicado.")
        return
    msg = json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    index = {"datos": datos, "firma": ed25519.sign(secret, msg).hex()}
    up = OUT / "subir"
    shutil.rmtree(up, ignore_errors=True)
    up.mkdir(parents=True)
    (up / "lineups.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    verify_index((up / "lineups.json").read_bytes())                 # comprobación final
    for m in changed:
        shutil.copy2(zips / maps[m]["file"], up / maps[m]["file"])
    total = sum(x["size"] for x in maps.values())
    print(f"\nÍndice v{datos['v']}: {len(maps)} mapas, {total / 2**20:.0f} MB en total; cambian {len(changed)}: "
          f"{', '.join(changed) or '—'}")
    print(f"Archivos para subir en {up}. Cuando estén subidos, copia subir\\lineups.json a {OUT}\\lineups.json")
    print("Desde esa carpeta (la primera vez crea antes la release como pre-release, ver arriba):")
    print(f"  gh release upload lineups --repo {version.REPO} --clobber " + " ".join(sorted(p.name for p in up.iterdir())))


if __name__ == "__main__":
    main()
