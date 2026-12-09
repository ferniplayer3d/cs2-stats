"""Prepara la versión instalable con todo dentro (para otro PC u otro usuario de Windows).

Deja en src-tauri\\paquete\\app\\ lo que el instalador mete junto al .exe (carpeta «app»):
- el código (app.py, cs2stats, static, tools\\vigilante.pyw), sin las páginas de csstats guardadas;
- Python 3.12 con las librerías del .venv (copia del Python instalado: no se descarga nada);
- ffmpeg (clips con la tarjeta gráfica), con su licencia GPL v3 y la lista de fuentes de gyan.dev;
- LICENSE y AVISOS-DE-TERCEROS.md;
- seed\\: los lineups de demos pro ya procesados (lineups.db). Las capturas no van: se descargan por
  mapa desde la release «lineups» (tools\\publicar_lineups.py);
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src-tauri" / "paquete" / "app"
# De dónde salen los lineups procesados (seed\lineups.db): por defecto data\ de esta carpeta;
# con --datos <carpeta> se puede usar otra (por ejemplo, la de la copia principal desde un worktree)
DATA = ROOT / "data"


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
    venv = Path(sys.prefix)   # el .venv con el que se ejecuta este script
    cfg = dict(l.split(" = ", 1) for l in (venv / "pyvenv.cfg").read_text().splitlines() if " = " in l)
    base = Path(cfg["home"])
    log("Python base:", base, cfg.get("version"))
    dst = OUT / "python"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "test", "tests", "idlelib",
                                  "tkinter", "turtledemo", "ensurepip", "Doc", "include", "libs", "tcl",
                                  "Scripts", "NEWS.txt")
    shutil.copytree(base, dst, ignore=skip)
    shutil.copytree(venv / "Lib" / "site-packages", dst / "Lib" / "site-packages",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "pip", "pip-*",
                                                  # el traductor se descarga al usarlo (cs2stats/optlibs.py)
                                                  "ctranslate2", "ctranslate2-*", "sentencepiece*",
                                                  # las demos las lee cs2-demo.exe (demolector), sin polars ni pyarrow
                                                  "demoparser2", "demoparser2-*", "polars", "polars-*",
                                                  "_polars_runtime*", "polars_runtime*", "pyarrow", "pyarrow-*",
                                                  "pyarrow.libs", "tqdm", "tqdm-*",
                                                  # ni pandas (el lector devuelve listas, cs2stats/demoparse.py)
                                                  "pandas", "pandas-*", "pandas.libs", "dateutil",
                                                  "python_dateutil-*", "tzdata", "tzdata-*",
                                                  # ni numpy (demoparse y clipenc ya no lo usan; el traductor
                                                  # tampoco lo necesita para traducir)
                                                  "numpy", "numpy-*", "numpy.libs"))
    copy_demolector()


def copy_demolector():
    """El lector de demos en Rust (demolector): hay que compilarlo antes con cargo build --release."""
    exe = ROOT / "demolector" / "target" / "release" / "cs2-demo.exe"
    if not exe.is_file():
        sys.exit(f"Falta {exe}: compílalo con «cargo build --release» en la carpeta demolector")
    (OUT / "tools" / "demolector").mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe, OUT / "tools" / "demolector" / "cs2-demo.exe")
    shutil.copy2(ROOT / "demolector" / "vendor" / "LICENSE-demoparser.txt",
                 OUT / "tools" / "demolector" / "LICENSE-demoparser.txt")
    log("demolector:", exe)


# ffmpeg para el instalador: la compilación «essentials» de gyan.dev (105 MB, con NVENC, AAC y loudnorm, que
# es lo que usan los clips) en vez de la «full» (220 MB). Va en externosfmpeg-essentials (fuera de Git).
EXTERNOS = ROOT / "externos"   # con --externos <carpeta> se puede usar otra


def copy_ffmpeg():
    FFMPEG_ESSENTIALS = EXTERNOS / "ffmpeg-essentials" / "bin" / "ffmpeg.exe"
    ff = str(FFMPEG_ESSENTIALS) if FFMPEG_ESSENTIALS.is_file() else shutil.which("ffmpeg")
    if not ff:
        sys.exit(f"No encuentro ffmpeg (ni {FFMPEG_ESSENTIALS} ni en el PATH)")
    if Path(ff).stat().st_size > 150 * 2**20:
        log(f"Aviso: {ff} es una compilación completa ({Path(ff).stat().st_size / 2**20:.0f} MB). "
            f"Con la «essentials» en {FFMPEG_ESSENTIALS.parent.parent} el instalador pesa unos 35 MB menos.")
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
    src = sqlite3.connect(DATA / "cs2stats.db")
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

    # Las capturas ya no van en el instalador: cada mapa se descarga al abrirlo (release «lineups»,
    # ver cs2stats/lineupspack.py y tools/publicar_lineups.py).


def size(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def main():
    global DATA, EXTERNOS
    if "--externos" in sys.argv:
        EXTERNOS = Path(sys.argv[sys.argv.index("--externos") + 1])
    if "--datos" in sys.argv:
        DATA = Path(sys.argv[sys.argv.index("--datos") + 1])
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
