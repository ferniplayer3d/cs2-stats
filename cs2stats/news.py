"""Noticias de CS2 y market cap de las skins.

- Versión: game/csgo/steam.inf de tu instalación + ISteamApps/UpToDateCheck (API pública de Steam).
- Noticias y notas de parche: ISteamNews/GetNewsForApp (anuncios oficiales de Valve, en BBCode).
- Market cap: historial diario de cs2cap.com (endpoint de su web, autorizado por el usuario).
  Se pide como mucho una vez cada 3 horas y se guarda en data/marketcap.json.
"""
import html
import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import db
from .config import DATA_DIR, cs2_game_dir

UA = {"User-Agent": "Mozilla/5.0 (cs2stats-local)", "Accept": "application/json"}
NEWS_TTL = 6 * 3600  # toda la pestaña se renueva cada 6 horas
CAP_TTL = 6 * 3600
CAP_FILE = DATA_DIR / "marketcap.json"
CAP_URL = "https://cs2cap.com/api/cs2c/v1/web/market/overview/history"
_cache = {}
_lock = threading.Lock()


def _get(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read())


# ---------- Versión ----------
def local_version():
    d = cs2_game_dir()
    inf = d / "steam.inf" if d else None
    if not inf or not inf.exists():
        return {}
    out = {}
    for line in inf.read_text(errors="ignore").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def version_info():
    v = local_version()
    info = {"patch": v.get("PatchVersion"), "client": v.get("ClientVersion"),
            "date": v.get("VersionDate"), "up_to_date": None, "required": None}
    if v.get("ClientVersion"):
        try:
            r = _cached("uptodate", lambda: _get("https://api.steampowered.com/ISteamApps/UpToDateCheck/v1/"
                                                 f"?appid=730&version={v['ClientVersion']}")["response"], NEWS_TTL)
            info["up_to_date"] = bool(r.get("up_to_date"))
            info["required"] = r.get("required_version")
        except Exception:
            pass
    return info


# ---------- Noticias ----------
def _cached(key, fn, ttl):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def bbcode(text):
    """BBCode de Steam -> HTML seguro (se escapa todo y luego se rehacen solo etiquetas conocidas)."""
    s = html.escape(text or "")
    s = s.replace("{STEAM_CLAN_IMAGE}", "https://clan.akamai.steamstatic.com/images")
    s = re.sub(r"\\\[", "[", s)
    s = re.sub(r"\\\]", "]", s)
    # [ MAPS ] y similares (secciones de las notas de parche) -> encabezado
    s = re.sub(r"\[p\]\s*\[\s*([A-Z0-9 &/\-]+?)\s*\]\s*\[/p\]", r"<h4>\1</h4>", s)
    s = re.sub(r"^\s*\[\s*([A-Z0-9 &/\-]{3,})\s*\]\s*$", r"<h4>\1</h4>", s, flags=re.M)
    s = re.sub(r"\[img\](https://[^\[\s\"]+)\[/img\]", r'<img src="\1" loading="lazy" alt="">', s)
    s = re.sub(r"\[img src=&quot;(https://[^&\s]+)&quot;\]\s*\[/img\]", r'<img src="\1" loading="lazy" alt="">', s)
    s = re.sub(r"\[url=&quot;?(https?://[^\]\s&]+)&quot;?\](.*?)\[/url\]",
               r'<a href="\1" target="_blank" rel="noopener">\2</a>', s, flags=re.S)
    s = re.sub(r"\[url=(https?://[^\]\s]+)\](.*?)\[/url\]", r'<a href="\1" target="_blank" rel="noopener">\2</a>', s, flags=re.S)
    for a, b in (("p", "p"), ("b", "b"), ("i", "i"), ("u", "u"), ("h1", "h3"), ("h2", "h3"), ("h3", "h4"),
                 ("list", "ul"), ("olist", "ol"), ("quote", "blockquote"), ("strike", "s"), ("code", "code")):
        s = re.sub(rf"\[{a}(?:[^\]]*)\]", f"<{b}>", s)
        s = s.replace(f"[/{a}]", f"</{b}>")
    s = s.replace("[*]", "<li>").replace("[/*]", "</li>")
    s = re.sub(r"\[/?[a-z0-9_]+(?:[^\]]*)\]", "", s)  # el resto de etiquetas fuera
    s = re.sub(r"<p>\s*</p>", "", s)
    if "<p>" not in s and "<li>" not in s:
        s = s.replace("\n", "<br>")
    return s.strip()


def _summary(body_html):
    """Secciones de un parche y cuántos cambios trae cada una."""
    out, cur = [], None
    for m in re.finditer(r"<h4>(.*?)</h4>|<li>", body_html):
        if m.group(1):
            cur = {"name": m.group(1).strip().title(), "n": 0}
            out.append(cur)
        elif cur:
            cur["n"] += 1
    return [c for c in out if c["n"]]


def news(count=15):
    def load():
        items = _get("https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
                     f"?appid=730&count={count}&maxlength=0&feeds=steam_community_announcements")["appnews"]["newsitems"]
        out = []
        for n in items:
            body = bbcode(n.get("contents"))
            is_update = bool(re.search(r"\bupdate\b|release notes", n.get("title", ""), re.I))
            img = re.search(r'<img src="([^"]+)"', body)
            item = {"id": n["gid"], "title": n.get("title"), "date": n.get("date"), "url": n.get("url"),
                    "update": is_update, "html": body, "image": img.group(1) if img else None,
                    "sections": _summary(body) if is_update else [],
                    "changes": body.count("<li>") if is_update else None, "lang": "en"}
            try:  # al español, sin internet (modelo local); si falla se queda en inglés
                from . import translate
                item.update(title=translate.title(item["title"]), html=translate.translate_html(body),
                            title_en=item["title"], html_en=body, lang="es")
            except Exception as e:
                print("[noticias] sin traducción:", e)
            out.append(item)
        return out
    return _cached("news", load, NEWS_TTL)


def refresh_all():
    """Lo que usa la pestaña Noticias, recargado de una vez (noticias + traducción + versión + market cap)."""
    for k in ("news", "uptodate"):
        _cache.pop(k, None)
    for fn in (news, version_info, lambda: marketcap(force=True)):
        try:
            fn()
        except Exception as e:
            print("[noticias]", e)
    _cache["refreshed"] = (time.time(), datetime.now(timezone.utc).isoformat(timespec="seconds"))


def last_refresh():
    hit = _cache.get("refreshed")
    return hit[1] if hit else None


def start_background(every_hours=6):
    def loop():
        time.sleep(20)
        while True:
            refresh_all()
            time.sleep(every_hours * 3600)
    threading.Thread(target=loop, daemon=True, name="news").start()


# ---------- Market cap ----------
# Dos fuentes con métodos distintos (no se mezclan en una misma línea):
#   cs2cap     -> automática cada 6 h, desde abril de 2026
#   pricempire -> historial diario desde agosto de 2013 (CS:GO). Su web bloquea a programas que no son un
#                 navegador, así que se importa el JSON que guardas desde el navegador (autorizado por el usuario).
SOURCES = {"pricempire": {"name": "Pricempire", "auto": False}, "cs2cap": {"name": "cs2cap.com", "auto": True}}
PRICEMPIRE_URL = ("https://pricempire.com/api-data/v2/trending/chart?app=cs2&provider=youpin&minPrice=0"
                  "&maxPrice=1000000&minChange24h=-100&maxChange24h=1000&minVolume24h=0&maxVolume24h=1000000&liquidity=0")

db.ex("""CREATE TABLE IF NOT EXISTS marketcap_points (   -- registro propio: se acumula y no se borra
    source TEXT, t TEXT, cap REAL, vol REAL, PRIMARY KEY (source, t))""")
if db.q1("SELECT name FROM sqlite_master WHERE name='marketcap_history'"):  # tabla de la versión anterior
    db.ex("INSERT OR IGNORE INTO marketcap_points SELECT 'cs2cap', t, cap, vol FROM marketcap_history")
    db.ex("DROP TABLE marketcap_history")


def _save_points(source, pts):
    with db.transaction() as c:
        c.executemany("INSERT OR REPLACE INTO marketcap_points (source, t, cap, vol) VALUES (?,?,?,?)",
                      [(source, p["t"], p["cap"], p.get("vol")) for p in pts])
    db.set_setting(f"marketcap_{source}_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))


def _db_points(source):
    return [{"t": r["t"], "cap": r["cap"], "vol": r["vol"]}
            for r in db.q("SELECT t, cap, vol FROM marketcap_points WHERE source=? ORDER BY t", (source,))]


def _fetch_cap():
    d = _get(CAP_URL, 60)
    _save_points("cs2cap", [{"t": p["t"], "cap": float(p["marketcap_usd"]), "vol": float(p.get("volume_24h_usd") or 0)}
                            for p in d.get("points", []) if p.get("marketcap_usd")])


def import_pricempire(data):
    """JSON de pricempire.com/api-data/v2/trending/chart: [{date, value (céntimos USD), item_count}, ...]."""
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    pts = []
    for p in data if isinstance(data, list) else []:
        try:
            t = datetime.fromisoformat(str(p["date"]).replace("Z", "+00:00")).astimezone(timezone.utc)
            v = float(p["value"]) / 100
        except Exception:
            continue
        if v > 0:
            pts.append({"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "cap": v, "vol": None})
    if len(pts) < 10:
        raise ValueError("Ese archivo no parece el historial de market cap de Pricempire")
    _save_points("pricempire", pts)
    return {"ok": True, "points": len(pts), "from": pts[0]["t"][:10], "to": pts[-1]["t"][:10]}


def marketcap(force=False, source=None):
    error = None
    last_cs2cap = db.get_setting("marketcap_cs2cap_at")
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(last_cs2cap)).total_seconds() if last_cs2cap else 1e12
    with _lock:
        if force or age > CAP_TTL:
            try:
                _fetch_cap()
            except Exception as e:
                error = f"No se pudo actualizar cs2cap ({e}); se muestran los datos guardados"
    avail = {s: db.q1("SELECT COUNT(*) n, MIN(t) a, MAX(t) b FROM marketcap_points WHERE source=?", (s,))
             for s in SOURCES}
    have = [s for s in SOURCES if avail[s]["n"]]
    if not have:
        return {"error": error or "Sin datos", "points": [], "sources": []}
    source = source if source in have else have[0]
    try:
        from .inventory import eur_rate
        rate = eur_rate()
    except Exception:
        rate = None
    pts = _db_points(source)
    last = pts[-1]
    t_last = datetime.fromisoformat(last["t"].replace("Z", "+00:00"))

    def change(days):
        target = t_last - timedelta(days=days)
        prev = [p for p in pts if datetime.fromisoformat(p["t"].replace("Z", "+00:00")) <= target + timedelta(hours=1)]
        if not prev:
            return None
        base = prev[-1]["cap"]
        return {"pct": round(100 * (last["cap"] - base) / base, 2), "abs": last["cap"] - base}

    ath = max(pts, key=lambda p: p["cap"])
    return {"points": pts, "last": last, "fetched": db.get_setting(f"marketcap_{source}_at"), "eur_rate": rate,
            "error": error, "source": source, "source_name": SOURCES[source]["name"], "auto": SOURCES[source]["auto"],
            "sources": [{"id": s, "name": SOURCES[s]["name"], "from": avail[s]["a"][:10], "to": avail[s]["b"][:10]} for s in have],
            "import_url": PRICEMPIRE_URL, "ath": ath,
            "changes": {"day": change(1), "week": change(7), "month": change(30), "year": change(365)}}


