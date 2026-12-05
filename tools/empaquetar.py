"""Prepara la versión instalable con todo dentro (para otro PC u otro usuario de Windows).

Deja en src-tauri\\paquete\\app\\ lo que el instalador mete junto al .exe (carpeta «app»):
- el código (app.py, cs2stats, static, tools\\vigilante.pyw), sin las páginas de csstats guardadas;
- Python 3.12 con las librerías del .venv (copia del Python instalado: no se descarga nada);
- ffmpeg (clips con la tarjeta gráfica), con su licencia GPL v3 y la lista de fuentes de gyan.dev;
- LICENSE y AVISOS-DE-TERCEROS.md;
- seed\\: los lineups de demos pro ya procesados (lineups.db) y sus capturas recomprimidas a JPEG 75
  (las originales ocupan ~2 GB y los instaladores NSIS no pueden pasar de 2 GB);
- instalada.txt: marca la versión instalada. Con ella los datos de cada usuario van a
  %LOCALAPPDATA%\\CS2 STATS (datos), en blanco la primera vez (ver cs2stats/config.py).

No se copia nada personal: ni data\\ (base de datos, token GSI, claves), ni demos\\, ni csstats\\.

Uso:  .venv\\Scripts\\python.exe tools\\empaquetar.py
Luego (PowerShell, desde src-tauri), sin rutas de este PC dentro del .exe (usuario de Windows, proyecto):
  $u=$env:USERPROFILE; $env:CARGO_ENCODED_RUSTFLAGS=(@("--remap-path-prefix=$u=~",
    "--remap-path-prefix=$u\\.cargo\\registry\\src=crates","--remap-path-prefix=$u\\.rustup=rustup",
    "--remap-path-prefix=X:\\APP CS2=app") -join [char]0x1f)
  cargo tauri build --config tauri.instalador.json --features instalador
"""
import shutil
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src-tauri" / "paquete" / "app"
JPEG_Q = 75


def log(*a):
    print(*a, flush=True)


def copy_code():
    shutil.copy2(ROOT / "app.py", OUT / "app.py")
    shutil.copy2(ROOT / "LEEME.md", OUT / "LEEME.md")
    for f in ("LICENSE", "AVISOS-DE-TERCEROS.md"):   # licencia de la app y de lo de terceros
        shutil.copy2(ROOT / f, OUT / f)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "Player statistics*")
    shutil.copytree(ROOT / "cs2stats", OUT / "cs2stats", ignore=skip)
    shutil.copytree(ROOT / "static", OUT / "static", ignore=skip)
    (OUT / "tools").mkdir()
    shutil.copy2(ROOT / "tools" / "vigilante.pyw", OUT / "tools" / "vigilante.pyw")
    shutil.copy2(ROOT / "tools" / "actualizar.py", OUT / "tools" / "actualizar.py")
    (OUT / "instalada.txt").write_text("Versión instalada: los datos de cada usuario van en "
                                       "%LOCALAPPDATA%\\CS2 STATS (datos).\n", encoding="utf-8")
    left = [p for p in (OUT / "cs2stats").rglob("*") if "Player statistics" in p.name]
    assert not left, f"quedan páginas de csstats: {left}"


def copy_python():
    venv = ROOT / ".venv"
    cfg = dict(l.split(" = ", 1) for l in (venv / "pyvenv.cfg").read_text().splitlines() if " = " in l)
    base = Path(cfg["home"])
    log("Python base:", base, cfg.get("version"))
    dst = OUT / "python"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "test", "tests", "idlelib",
                                  "tkinter", "turtledemo", "ensurepip", "Doc", "include", "libs", "tcl",
                                  "Scripts", "NEWS.txt")
    shutil.copytree(base, dst, ignore=skip)
    shutil.copytree(venv / "Lib" / "site-packages", dst / "Lib" / "site-packages",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "pip", "pip-*"))


def copy_ffmpeg():
    ff = shutil.which("ffmpeg")
    if not ff:
        sys.exit("No encuentro ffmpeg en el PATH")
    (OUT / "tools" / "ffmpeg").mkdir(parents=True)
    shutil.copy2(ff, OUT / "tools" / "ffmpeg" / "ffmpeg.exe")
    # GPL v3: el texto de la licencia y la lista de fuentes de la compilación van junto al programa
    build = Path(ff).resolve().parent.parent
    for src, dst in (("LICENSE", "LICENSE.txt"), ("README.txt", "README.txt")):
        if not (build / src).is_file():
            sys.exit(f"Falta {src} de la compilación de ffmpeg ({build}): hace falta por su licencia GPL")
        shutil.copy2(build / src, OUT / "tools" / "ffmpeg" / dst)
    log("ffmpeg:", ff)


def make_seed():
    seed = OUT / "seed"
    seed.mkdir()
    src = sqlite3.connect(ROOT / "data" / "cs2stats.db")
    dst = sqlite3.connect(seed / "lineups.db")
    for t in ("nade_throws", "nade_places", "nade_ids", "pro_demos"):
        sql = src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()[0]
        dst.execute(sql)
        rows = src.execute(f"SELECT * FROM {t}").fetchall()
        if rows:
            dst.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(rows[0]))})", rows)
        log(f"seed {t}: {len(rows)}")
    # Las rutas de las demos son de este PC: allí solo se ve el nombre del archivo (igual en las dos
    # tablas, para que «Quitar» siga funcionando). Sin favoritos: son de cada usuario.
    # Vale para demos de cualquier carpeta (no solo demos\pro): se queda solo el nombre del archivo.
    dst.create_function("solo_nombre", 1, lambda s: s if s is None else str(s).replace("/", "\\").rsplit("\\", 1)[-1],
                        deterministic=True)
    for t, col in (("pro_demos", "path"), ("nade_throws", "demo")):
        dst.execute(f"UPDATE {t} SET {col} = solo_nombre({col}) WHERE {col} LIKE '%\\%' OR {col} LIKE '%/%'")
        left = dst.execute(f"SELECT COUNT(*) FROM {t} WHERE {col} LIKE '%\\%' OR {col} LIKE '%/%' "
                           f"OR {col} LIKE '_:%'").fetchone()[0]
        assert not left, f"quedan rutas de este PC en {left} filas de {t}"
    dst.commit()
    dst.execute("VACUUM")
    dst.close()
    src.close()

    from PIL import Image
    shots = ROOT / "data" / "lineups"
    files = sorted(shots.rglob("*.jpg"))

    def one(f):
        o = seed / "lineups" / f.relative_to(shots)
        o.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(f) as im:
            im.save(o, "JPEG", quality=JPEG_Q, optimize=True, progressive=True)
        return o.stat().st_size

    with ThreadPoolExecutor(8) as ex:
        total = sum(ex.map(one, files))
    log(f"capturas: {len(files)} -> {total / 2**30:.2f} GB")


def size(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def main():
    if OUT.parent.exists():
        shutil.rmtree(OUT.parent)
    OUT.mkdir(parents=True)
    copy_code()
    # Página de licencia del instalador: UTF-8 con BOM para que NSIS muestre bien las tildes
    (OUT.parent / "LICENSE.txt").write_text((ROOT / "LICENSE").read_text(encoding="utf-8"), encoding="utf-8-sig")
    copy_python()
    copy_ffmpeg()
    make_seed()
    for d in sorted(OUT.iterdir()):
        log(f"{d.name:14} {size(d) / 2**20:8.0f} MB" if d.is_dir() else f"{d.name:14} (archivo)")
    log(f"TOTAL          {size(OUT) / 2**20:8.0f} MB")


if __name__ == "__main__":
    main()
