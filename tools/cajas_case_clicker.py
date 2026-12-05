"""Genera static/cajas.json (las cajas de armas de CS2 con sus skins) para el Case Clicker.

Origen: crates.json del proyecto CSGO-API (github.com/ByMykel/CSGO-API, licencia MIT), descargado a mano:
    python tools/cajas_case_clicker.py ruta/a/crates.json

Solo guarda lo que usa el juego: nombre, fecha, rareza y el código de la imagen de Steam de cada caja y skin
(las imágenes se cargan desde los servidores de Steam al verlas). Las cajas van de la más nueva a la más
antigua, que en el mercado real suelen ser también las más caras.
"""
import json
import sys
from pathlib import Path

BASE = "https://community.akamai.steamstatic.com/economy/image/"
RAR = {"rarity_rare_weapon": "mil", "rarity_mythical_weapon": "res", "rarity_legendary_weapon": "cla",
       "rarity_ancient_weapon": "cov"}


def img(url):
    url = url or ""
    for pre in (BASE, "https://community.cloudflare.steamstatic.com/economy/image/"):
        if url.startswith(pre):
            return url[len(pre):]
    return ""


def main(src):
    data = json.loads(Path(src).read_text(encoding="utf-8"))
    out = []
    for c in data:
        if c.get("type") != "Case" or not c.get("contains"):
            continue
        items = {k: [] for k in ("mil", "res", "cla", "cov", "gold")}
        for s in c["contains"]:
            k = RAR.get((s.get("rarity") or {}).get("id"))
            if k and img(s.get("image")):
                items[k].append([s["name"], img(s["image"])])
        seen = set()
        for s in c.get("contains_rare") or []:
            if s["name"] not in seen and img(s.get("image")):
                seen.add(s["name"])
                items["gold"].append([s["name"], img(s["image"])])
        if not all(items[k] for k in ("mil", "res", "cla", "cov")):
            print("  sin todas las rarezas, se salta:", c["name"])
            continue
        out.append({"id": c["id"], "name": c["name"], "date": "-".join(p.zfill(2) for p in (c.get("first_sale_date") or "").split("/")),
                    "img": img(c.get("image")), "items": items})
    out.sort(key=lambda c: c["date"], reverse=True)
    dst = Path(__file__).resolve().parent.parent / "static" / "cajas.json"
    dst.write_text(json.dumps({"base": BASE, "fuente": "CSGO-API (ByMykel, MIT)", "cases": out},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out)} cajas: {dst} ({dst.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
