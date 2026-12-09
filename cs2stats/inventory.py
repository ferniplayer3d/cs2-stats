"""Valor de tu inventario de CS2 con los precios de CSFloat, en euros.

- Inventario: steamcommunity.com/inventory/<tu steamid>/730/2 (debe ser público). Se pide de 75 en 75:
  Steam rechaza (429) las peticiones grandes.
- Precios: csfloat.com/api/v1/listings/price-list (precio más bajo publicado de cada objeto, en céntimos de USD).
- Cambio USD→EUR: csfloat.com/api/v1/meta/exchange-rates (el mismo que usa CSFloat en su web).
Cada actualización se guarda como foto, para ver la evolución del valor.
"""
import json
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime

from . import db

UA = {"User-Agent": "Mozilla/5.0 (cs2stats-local)", "Accept": "application/json"}
PRICE_TTL = 3600
status = {"running": False, "message": None}
_lock = threading.Lock()
_cache = {}

db.ex("""CREATE TABLE IF NOT EXISTS inventory_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, steamid TEXT, total_eur REAL, items INTEGER,
    priced INTEGER, eur_rate REAL, data TEXT)""")


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < PRICE_TTL:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def prices():
    """{market_hash_name: (céntimos USD, cantidad publicada)}"""
    return _cached("prices", lambda: {p["market_hash_name"]: (p["min_price"], p.get("quantity"))
                                      for p in _get("https://csfloat.com/api/v1/listings/price-list", 90)})


def eur_rate():
    return _cached("eur", lambda: float(_get("https://csfloat.com/api/v1/meta/exchange-rates")["data"]["eur"]))


def fetch_inventory(steamid, props=None):
    """(assets, descripciones). Si se pasa «props» (dict), se llena con las propiedades de cada objeto
    (assetid -> [{propertyid, ...}]): patrón, desgaste y el certificado con el resto de datos."""
    assets, descs, start = [], {}, None
    for _ in range(100):
        url = f"https://steamcommunity.com/inventory/{steamid}/730/2?l=english&count=75"
        if start:
            url += f"&start_assetid={start}"
        for attempt in range(4):
            try:
                d = _get(url)
                break
            except urllib.error.HTTPError as e:
                if e.code == 403:
                    raise ValueError("Tu inventario de Steam es privado: hazlo público en Steam → Perfil → "
                                     "Editar perfil → Privacidad → Inventario: Público") from None
                if e.code == 429 and attempt < 3:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise ValueError(f"Steam respondió {e.code} al pedir el inventario "
                                 "(si es 429, espera unos minutos)") from None
        if not d:
            raise ValueError("Steam no devolvió el inventario (¿es privado?)")
        assets += d.get("assets", [])
        if props is not None:
            for ap in d.get("asset_properties") or []:
                props[ap.get("assetid")] = ap.get("asset_properties") or []
        for x in d.get("descriptions", []):
            descs[(x["classid"], x["instanceid"])] = x
        if not d.get("more_items"):
            break
        start = d.get("last_assetid")
        time.sleep(1.2)
    return assets, descs


def _rarity(desc):
    for t in desc.get("tags", []):
        if t.get("category") == "Rarity":
            return t.get("localized_tag_name"), "#" + t["color"] if t.get("color") else None
    return None, None


def my_steamid():
    act = db.active_account()
    if act:
        return act   # el inventario es el de la cuenta que estás viendo en la app
    r = db.q1("SELECT my_steamid FROM matches WHERE my_steamid LIKE '7656%' GROUP BY my_steamid ORDER BY COUNT(*) DESC LIMIT 1")
    return r["my_steamid"] if r else db.get_setting("gsi_steamid")


def refresh():
    if not _lock.acquire(blocking=False):
        return
    try:
        status.update(running=True, message="Leyendo tu inventario de Steam…")
        sid = my_steamid()
        if not sid:
            raise ValueError("No sé cuál es tu cuenta de Steam todavía")
        assets, descs = fetch_inventory(sid)
        status["message"] = "Consultando precios de CSFloat…"
        pr, rate = prices(), eur_rate()
        counts = Counter()
        for a in assets:
            counts[(a["classid"], a["instanceid"])] += int(a.get("amount") or 1)
        items = {}
        for key, n in counts.items():
            dsc = descs.get(key)
            if not dsc:
                continue
            name = dsc.get("market_hash_name") or dsc.get("name")
            it = items.get(name)
            if not it:
                rarity, color = _rarity(dsc)
                p = pr.get(name)
                it = items[name] = {
                    "name": name, "qty": 0, "icon": dsc.get("icon_url"), "type": dsc.get("type"),
                    "rarity": rarity, "color": color or ("#" + dsc["name_color"] if dsc.get("name_color") else None),
                    "marketable": bool(dsc.get("marketable")), "tradable": bool(dsc.get("tradable")),
                    "unit_eur": round(p[0] / 100 * rate, 2) if p else None,
                }
            it["qty"] += n
        for it in items.values():
            it["total_eur"] = round(it["unit_eur"] * it["qty"], 2) if it["unit_eur"] is not None else None
        lst = sorted(items.values(), key=lambda i: -(i["total_eur"] or 0))
        total = round(sum(i["total_eur"] or 0 for i in lst), 2)
        db.insert("inventory_snapshots", {
            "at": datetime.now().isoformat(timespec="seconds"), "steamid": sid, "total_eur": total,
            "items": sum(i["qty"] for i in lst), "priced": sum(i["qty"] for i in lst if i["unit_eur"] is not None),
            "eur_rate": rate, "data": json.dumps(lst, ensure_ascii=False)})
        status["message"] = None
    except Exception as e:
        traceback.print_exc()
        status["message"] = f"Error: {e}"
    finally:
        status["running"] = False
        _lock.release()


def latest():
    sid = my_steamid() or ""
    s = db.q1("SELECT * FROM inventory_snapshots WHERE steamid=? ORDER BY at DESC LIMIT 1", (sid,))
    if s:
        s["data"] = json.loads(s["data"])
    hist = db.q("SELECT at, total_eur FROM inventory_snapshots WHERE steamid=? ORDER BY at", (sid,))
    return {"snapshot": s, "history": hist, "status": status}


def start_background(every_hours=6):
    def loop():
        time.sleep(30)
        while True:
            last = db.q1("SELECT at FROM inventory_snapshots WHERE steamid=? ORDER BY at DESC LIMIT 1",
                         (my_steamid() or "",))
            age = (datetime.now() - datetime.fromisoformat(last["at"])).total_seconds() if last else 1e9
            if age > every_hours * 3600:
                refresh()
            time.sleep(1800)
    threading.Thread(target=loop, daemon=True, name="inventory").start()
