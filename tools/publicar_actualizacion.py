"""Prepara una actualización para publicarla en GitHub (ver cs2stats/updater.py).

Antes: sube VERSION en cs2stats/version.py (y RUNTIME si cambiaron Python, las librerías o la ventana).

Uso:
  .venv\\Scripts\\python.exe tools\\publicar_actualizacion.py --notas "Arreglado X" "Nuevo Y"
  (con --instalador "ruta\\al\\instalador.exe" si subiste RUNTIME: hace falta el instalador completo)

Deja en publicar\\<versión>\\ los archivos para subir a una release nueva del repositorio
version.REPO, con la etiqueta v<versión>:
- actualizacion.json (firmado con data\\firma_actualizaciones.key, que solo está en este PC);
- codigo-<versión>.zip;
- CS2-STATS-instalador-<versión>.exe (solo si se pasa --instalador).
La app de cada usuario lo encuentra en «releases/latest», así que la release tiene que ser la última
(no «pre-release»).
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cs2stats import ed25519, version  # noqa: E402

KEY = ROOT / "data" / "firma_actualizaciones.key"
# Lo que lleva una actualización de código (igual que CODE en tools/actualizar.py)
CODE = ["app.py", "LEEME.md", "LICENSE", "AVISOS-DE-TERCEROS.md", "cs2stats", "static", "tools/vigilante.pyw",
        "tools/actualizar.py"]


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def build_zip(dest):
    skip = ("__pycache__", ".pyc", "Player statistics")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in CODE:
            p = ROOT / rel
            files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
            for f in files:
                arc = f.relative_to(ROOT).as_posix()
                if any(s in arc for s in skip):
                    continue
                z.write(f, arc)
    names = zipfile.ZipFile(dest).namelist()
    assert not any("Player statistics" in n for n in names), "se ha colado una página de csstats"
    return len(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notas", nargs="+", required=True, help="novedades, una por frase")
    ap.add_argument("--instalador", help="instalador completo (obligatorio si subiste RUNTIME)")
    a = ap.parse_args()
    if not version.REPO:
        sys.exit("Falta REPO en cs2stats/version.py (\"usuario/repositorio\" de GitHub)")
    if not KEY.is_file():
        sys.exit(f"No encuentro la clave de firma {KEY}")
    secret = KEY.read_bytes()
    if ed25519.public_key(secret).hex() != version.PUBLIC_KEY:
        sys.exit("La clave de firma no corresponde a PUBLIC_KEY de version.py")
    if version.RUNTIME > 1 and not a.instalador:
        print("Aviso: RUNTIME > 1. Si lo has subido en esta versión, pasa --instalador.")

    v = version.VERSION
    out = ROOT / "publicar" / v
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    base = f"https://github.com/{version.REPO}/releases/download/v{v}/"

    zname = f"codigo-{v}.zip"
    n = build_zip(out / zname)
    datos = {"version": v, "runtime": version.RUNTIME, "fecha": date.today().isoformat(), "notas": a.notas,
             "codigo": {"url": base + zname, "sha256": sha256(out / zname), "size": (out / zname).stat().st_size}}
    if a.instalador:
        iname = f"CS2-STATS-instalador-{v}.exe"
        shutil.copy2(a.instalador, out / iname)
        datos["instalador"] = {"url": base + iname, "sha256": sha256(out / iname),
                               "size": (out / iname).stat().st_size}
    msg = json.dumps(datos, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    firma = ed25519.sign(secret, msg).hex()
    (out / "actualizacion.json").write_text(json.dumps({"datos": datos, "firma": firma}, ensure_ascii=False,
                                                       indent=1), encoding="utf-8")
    from cs2stats import updater
    updater.verify_manifest((out / "actualizacion.json").read_bytes())   # comprobación final

    files = " ".join(sorted(p.name for p in out.iterdir()))
    print(f"Actualización {v} lista en {out} ({n} archivos de código).")
    print("Publícala (GitHub CLI, ya con la sesión iniciada) desde esa carpeta:")
    print(f'  gh release create v{v} --repo {version.REPO} --title "CS2 STATS {v}" --latest --notes "..." {files}')


if __name__ == "__main__":
    main()
