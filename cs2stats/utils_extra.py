"""Comodidades: avisos de Windows, copias de seguridad de la base de datos y alertas de precio de skins."""
import json
import sqlite3
import subprocess
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import db
from .config import DATA_DIR, DB_PATH

BACKUP_KEEP = 10
BACKUP_EVERY_DAYS = 7
ALERT_EVERY_MIN = 60

db.ex("""CREATE TABLE IF NOT EXISTS price_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT, cond TEXT, price_eur REAL, active INTEGER DEFAULT 1,
    created_at TEXT, last_price REAL, checked_at TEXT, triggered_at TEXT)""")


# ---------------------------------------------------------------- Avisos de Windows
def notifications_on():
    return db.get_setting("notify_enabled", "1") == "1"


def notify(title, body, force=False):
    """Notificación de Windows (la de la esquina inferior derecha). No necesita instalar nada."""
    if not force and not notifications_on():
        return False
    from .winnotify import toast
    return toast(title, body)


def notify_async(title, body):
    threading.Thread(target=notify, args=(title, body), daemon=True).start()


# ---------------------------------------------------------------- Copias de seguridad
# Van a la carpeta que elige cada usuario (Configuración → Archivos guardados, o la primera vez que pulsa
# «Hacer copia ahora»). Sin carpeta elegida no hay carpeta por defecto ni copias automáticas.
def backup_dir():
    v = db.get_setting("backup_dir")
    return Path(v) if v else None


def make_backup(reason="manual"):
    d = backup_dir()
    if d is None:
        raise ValueError("Primero elige la carpeta de las copias de seguridad")
    d.mkdir(parents=True, exist_ok=True)
    name = f"cs2stats-{datetime.now():%Y%m%d-%H%M%S}-{reason}.db"
    dest = d / name
    src = sqlite3.connect(DB_PATH)
    try:
        out = sqlite3.connect(dest)
        with out:
            src.backup(out)  # copia coherente aunque la app esté escribiendo
        out.close()
    finally:
        src.close()
    prune_backups()
    db.set_setting("last_backup", datetime.now().isoformat(timespec="seconds"))
    return {"name": name, "size": dest.stat().st_size}


def list_backups():
    d = backup_dir()
    if d is None or not d.is_dir():
        return []
    fs = sorted(d.glob("cs2stats-*.db"), key=lambda f: f.name, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size,
             "at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
             "auto": "-auto" in f.name} for f in fs]


def prune_backups(keep=BACKUP_KEEP):
    d = backup_dir()
    if d is None:
        return
    for f in sorted(d.glob("cs2stats-*.db"), key=lambda f: f.name, reverse=True)[keep:]:
        try:
            f.unlink()
        except OSError:
            pass


def backup_path(name):
    d = backup_dir()
    if d is None:
        return None
    p = (d / name).resolve()
    if p.parent != d.resolve() or not p.name.startswith("cs2stats-") or p.suffix != ".db" or not p.exists():
        return None
    return p


# ---------------------------------------------------------------- Alertas de precio
def inventory_items():
    """Objetos de tu último inventario con su precio actual (para elegir alertas)."""
    from . import inventory  # (crea su tabla si la app aún no la ha creado)
    s = db.q1("SELECT data FROM inventory_snapshots WHERE steamid=? ORDER BY at DESC LIMIT 1",
              (inventory.my_steamid() or "",))
    if not s:
        return []
    items = json.loads(s["data"])
    return [{"name": i["name"], "unit_eur": i.get("unit_eur"), "icon": i.get("icon"), "color": i.get("color"), "qty": i.get("qty")}
            for i in items if i.get("unit_eur") is not None and i.get("marketable")]


def alerts():
    return db.q("SELECT * FROM price_alerts ORDER BY active DESC, id DESC")


def add_alert(item, cond, price):
    if cond not in ("above", "below"):
        raise ValueError("Condición no válida")
    price = float(price)
    if price <= 0 or not item:
        raise ValueError("Pon un objeto y un precio mayor que 0")
    cur = next((i["unit_eur"] for i in inventory_items() if i["name"] == item), None)
    return db.insert("price_alerts", {"item": item, "cond": cond, "price_eur": round(price, 2), "active": 1,
                                      "created_at": datetime.now().isoformat(timespec="seconds"), "last_price": cur})


def delete_alert(aid):
    db.ex("DELETE FROM price_alerts WHERE id=?", (int(aid),))


def check_alerts():
    """Compara cada alerta activa con el precio actual de CSFloat y avisa (una vez) si se cumple."""
    act = db.q("SELECT * FROM price_alerts WHERE active=1")
    if not act:
        return 0
    from .inventory import eur_rate, prices
    pr, rate = prices(), eur_rate()
    fired = 0
    now = datetime.now().isoformat(timespec="seconds")
    for a in act:
        p = pr.get(a["item"])
        if not p:
            continue
        eur = round(p[0] / 100 * rate, 2)
        hit = eur >= a["price_eur"] if a["cond"] == "above" else eur <= a["price_eur"]
        db.update("price_alerts", {"last_price": eur, "checked_at": now,
                                   **({"active": 0, "triggered_at": now} if hit else {})}, "id=?", (a["id"],))
        if hit:
            fired += 1
            word = "ha subido a" if a["cond"] == "above" else "ha bajado a"
            notify("Alerta de precio · CS2 STATS",
                   f"{a['item']} {word} {eur:.2f} € (tu alerta: {a['price_eur']:.2f} €)".replace(".", ","))
    return fired


def start_background():
    def loop():
        time.sleep(60)
        while True:
            try:
                check_alerts()
            except Exception:
                traceback.print_exc()
            try:
                last = db.get_setting("last_backup")
                age = (datetime.now() - datetime.fromisoformat(last)).days if last else 999
                if age >= BACKUP_EVERY_DAYS and backup_dir() is not None:
                    make_backup("auto")
            except Exception:
                traceback.print_exc()
            time.sleep(ALERT_EVERY_MIN * 60)
    threading.Thread(target=loop, daemon=True, name="utils-extra").start()
