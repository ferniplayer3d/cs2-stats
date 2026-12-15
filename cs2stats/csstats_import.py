"""Importa una página de perfil de csstats.gg guardada con Ctrl+S (Página web completa).

Lee la lista de partidas (todas las que estaban cargadas en la página) y una
foto de tus totales: resumen, clutches, entradas, mapas y armas.
"""
import html as htmllib
import json
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser

from . import db, ratingest

TAG = re.compile(r"<[^>]+>")


def _txt(s):
    return htmllib.unescape(TAG.sub("", s)).strip()


def _num(s, cast=float):
    s = _txt(s).replace(",", "").replace("%", "").strip()
    try:
        return cast(s)
    except ValueError:
        return None


# ---------- Partidas ----------
def parse_matches(src):
    i = src.find('id="match-list-body"')
    if i < 0:
        return []
    body = src[i:]
    body = body[: body.find("</tbody>")]
    out = []
    for tr_attrs, row in re.findall(r"<tr([^>]*)>(.*?)</tr>", body, re.S):
        mid = re.search(r"/match/(\d+)", tr_attrs + row)
        tds = [c for _, c in re.findall(r"<td([^>]*)>(.*?)</td>", row, re.S)]
        if not mid or len(tds) < 20:
            continue
        ts = re.search(r'data-timestamp="(\d+)"', tds[0])
        score = re.search(r"(\d+)\s*:\s*(\d+)", _txt(tds[3]))
        if not ts or not score:
            continue
        mine, theirs = int(score.group(1)), int(score.group(2))
        rank_html = tds[4]
        sort_rank = re.search(r'data-sort-rank="(\d+)"', row)
        mode, rank_value, p_old, p_new = None, None, None, None
        if "cs2rating" in rank_html:
            mode = "premier"
            vals = [_num(v, int) for v in
                    re.findall(r'class="cs2rating[^"]*"[^>]*>\s*<span>(.*?)</span>', rank_html, re.S)]
            vals = [v for v in vals if v]  # "---" = sin rating (partidas de calibración)
            if len(vals) >= 2:
                p_old, p_new = vals[0], vals[-1]
            elif vals:
                p_new = vals[0]
        elif re.search(r"level\d+\.png", rank_html):
            mode = "faceit"
            rank_value = int(sort_rank.group(1)) if sort_rank else None
        elif re.search(r'class="q_[0-9a-f]+"', rank_html):
            mode = "competitive"
            rank_value = int(sort_rank.group(1)) if sort_rank else None
        else:
            mode = "wingman" if max(mine, theirs) <= 9 and mine + theirs <= 17 else "unranked"
        k, d, a = (_num(tds[j], int) or 0 for j in (5, 6, 7))
        hs_pct, adr = _num(tds[9]), _num(tds[10])
        rounds = mine + theirs
        clutch = {f"1v{n}": _num(tds[11 + (5 - n)], int) or 0 for n in range(5, 0, -1)}
        out.append({
            "external_id": mid.group(1),
            "played_at": datetime.fromtimestamp(int(ts.group(1))).isoformat(timespec="seconds"),
            "map": _txt(tds[2]),
            "mode": mode,
            "my_score": mine, "enemy_score": theirs,
            "result": "W" if mine > theirs else "L" if mine < theirs else "T",
            "rounds": rounds,
            "kills": k, "deaths": d, "assists": a,
            "hs_kills": round(k * hs_pct / 100) if hs_pct is not None else None,
            "damage": round(adr * rounds) if adr is not None and rounds else None,
            "k5": _num(tds[16], int) or 0, "k4": _num(tds[17], int) or 0, "k3": _num(tds[18], int) or 0,
            "clutch_won": sum(clutch.values()),
            "csstats_rating": _num(tds[19]),
            "rank_value": rank_value,
            "premier_old": p_old, "premier_new": p_new,
            "has_banned": int("has-banned" in tr_attrs),
        })
    return out


# ---------- Foto del perfil (totales) ----------
class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.lines = []

    def handle_starttag(self, t, a):
        if t in ("script", "style", "svg"):
            self.skip += 1

    def handle_endtag(self, t):
        if t in ("script", "style", "svg"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, d):
        if not self.skip and d.strip():
            self.lines.append(d.strip())


def _tables(src):
    """Devuelve [(cabeceras, filas)] de todas las <table> con texto plano."""
    out = []
    for t in re.findall(r"<table[^>]*>(.*?)</table>", src, re.S):
        heads = [_txt(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", t, re.S)]
        rows = []
        for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
            cells = [_txt(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
            if cells:
                rows.append(cells)
        out.append((heads, rows))
    return out


def parse_profile(src):
    p = _Text()
    p.feed(src)
    L = p.lines
    prof = {}
    # Nombre: la línea antes de "Copy"
    for i, l in enumerate(L):
        if l == "Copy" and i:
            prof["name"] = L[i - 1]
            break
    # Resumen: etiqueta seguida de su valor, a partir de la pestaña "Stats"
    try:
        start = next(i for i, l in enumerate(L) if l == "Stats" and L[i + 1] == "Graphs")
    except StopIteration:
        start = 0
    labels = ["K/D", "HLTV Rating", "Win Rate", "Played", "Won", "Lost", "Tied", "HS%", "Kills",
              "Deaths", "Assists", "Headshots", "ADR", "KAST", "Damage", "Rounds"]
    summ = {}
    for i in range(start, min(start + 200, len(L) - 1)):
        if L[i] in labels and L[i] not in summ:
            summ[L[i]] = L[i + 1]
    prof["summary"] = summ
    # Clutches: "1v1" "64%" "W:" "134" "/ L:" "74"
    cl = {}
    for i in range(start, min(start + 300, len(L) - 6)):
        if re.fullmatch(r"1v[1-5X]", L[i]) and L[i] not in cl and L[i + 1].endswith("%"):
            entry = {"pct": L[i + 1]}
            if L[i + 2] == "W:":
                entry.update(w=L[i + 3], l=L[i + 5])
            cl[L[i]] = entry
    prof["clutch"] = cl
    # Entradas
    try:
        j = L.index("Entry Success", start + 1)
        j = L.index("Entry Success", j + 1)
        prof["entry"] = {"success": L[j + 1:j + 4], "attempts": L[L.index("Entry Attempts", j) + 1:L.index("Entry Attempts", j) + 4],
                         "cols": ["Total", "T", "CT"]}
    except (ValueError, IndexError):
        pass
    # Premier: temporada actual y mejores
    try:
        j = L.index("Premier")  # primera aparición = tarjeta de Premier
        seg = L[j:j + 60]
        cur = seg.index("Current")
        prof["premier"] = {
            "season": seg[1] if seg[1].startswith("Season") else None,
            "wins": seg[cur - 1],
            "current": int((seg[cur + 1] + seg[cur + 2]).replace(",", "")),
            "best": int((seg[cur + 4] + seg[cur + 5]).replace(",", "")),
        }
    except (ValueError, IndexError):
        pass
    # Temporadas anteriores: tabla "Season Wins Current Best" → S4 2026 63 10 ,474 14 ,382 ...
    try:
        j = next(i for i in range(len(L) - 4) if L[i:i + 4] == ["Season", "Wins", "Current", "Best"])
        seasons, k = [], j + 4

        def rating(k):
            if k + 1 < len(L) and L[k + 1].startswith(","):
                return _num(L[k] + L[k + 1], int), k + 2
            return _num(L[k], int), k + 1

        while k < len(L) and re.fullmatch(r"S\d+", L[k]):
            name, year, wins = L[k], L[k + 1], L[k + 2]
            cur, k = rating(k + 3)
            best, k = rating(k)
            seasons.append({"season": int(name[1:]), "year": year, "wins": wins, "final": cur, "best": best})
        if prof.get("premier", {}).get("season"):
            n = _num(prof["premier"]["season"].replace("Season", ""), int)
            prof["premier"]["number"] = n
        prof["premier_seasons"] = seasons
    except StopIteration:
        pass

    # Mapas (bloque de divs): cabecera de 9 columnas y luego grupos de 9 valores
    mh = ["Map", "Times Played", "WR%", "K/D", "ADR", "Rating", "KAST", "T WR%", "CT WR%"]
    for i in range(len(L) - 9):
        if L[i:i + 9] == mh:
            maps, j = [], i + 9
            while j + 9 <= len(L) and re.fullmatch(r"(de|cs|ar|dz)_\w+", L[j]):
                maps.append(dict(zip(mh, L[j:j + 9])))
                j += 9
            prof["maps"] = maps
            break

    for heads, rows in _tables(src):
        h = [x.lower() for x in heads]
        if "accuracy" in h and "kills" in h:
            heads = list(heads)
            # Columnas: [icono, nombre, Kills, ...]
            if len(heads) > 1 and heads[1] == "":
                heads[1] = "Weapon"
            prof["weapons"] = [{k: v for k, v in zip(heads, r) if k} for r in rows]
    return prof


# ---------- Guardar ----------
def _twin(m):
    cands = db.q("""SELECT * FROM matches WHERE external_id IS NULL AND source!='csstats'
                    AND map=? AND my_score=? AND enemy_score=?""",
                 (m["map"], m["my_score"], m["enemy_score"]))
    t = datetime.fromisoformat(m["played_at"])
    best = None
    for c in cands:
        # Mismo marcador no basta: tus kills y muertes también deben coincidir
        if abs((c["kills"] or 0) - m["kills"]) > 1 or abs((c["deaths"] or 0) - m["deaths"]) > 1:
            continue
        try:
            dt = abs(datetime.fromisoformat(c["played_at"]) - t)
        except Exception:
            continue
        # Las demos llevan la fecha de descarga, que puede ser días después
        if dt < timedelta(days=4) and (best is None or dt < best[0]):
            best = (dt, c)
    return best[1] if best else None


def import_html(src):
    matches = parse_matches(src)
    profile = parse_profile(src)
    if not matches and not profile.get("summary"):
        raise ValueError("No encontré datos de csstats.gg en ese archivo. "
                         "Guarda tu perfil con Ctrl+S → «Página web, completa».")
    new = updated = merged = 0
    # El SteamID del perfil viene en los enlaces de la propia página
    sid = re.search(r"csstats\.gg/player/(7656\d{13})", src)
    me = sid.group(1) if sid else db.get_setting("gsi_steamid")
    for m in matches:
        ext = db.q1("SELECT id FROM matches WHERE external_id=?", (m["external_id"],))
        if ext:
            keep = {k: m[k] for k in ("csstats_rating", "has_banned", "rank_value")}
            src_row = db.q1("SELECT source FROM matches WHERE id=?", (ext["id"],))
            if src_row["source"] == "csstats":
                keep = dict(m, rating_est=None)     # el marcador pudo cambiar: se vuelve a estimar el rating
            db.update("matches", keep, "id=?", (ext["id"],))
            updated += 1
            continue
        twin = _twin(m)
        if twin:
            upd = {"external_id": m["external_id"], "csstats_rating": m["csstats_rating"],
                   "has_banned": m["has_banned"], "rank_value": m["rank_value"],
                   "played_at": m["played_at"], "clutch_won": m["clutch_won"]}
            if twin.get("premier_new") is None and m["premier_new"]:
                upd.update(premier_old=m["premier_old"], premier_new=m["premier_new"])
            if twin.get("mode") in (None, "unknown"):
                upd["mode"] = m["mode"]
            db.update("matches", upd, "id=?", (twin["id"],))
            merged += 1
            continue
        # El rating de la partida es el 3.0 estimado con el marcador (misma escala que el de las demos); el de
        # csstats se guarda aparte, tal cual, en csstats_rating
        row = dict(m, source="csstats", status="finished", ended_at=m["played_at"], my_steamid=me,
                   my_name=profile.get("name"))
        row["rating"] = ratingest.estimate(row) or m["csstats_rating"]
        db.insert("matches", row)
        new += 1
    try:
        ratingest.backfill()
    except Exception as e:
        print("[csstats] rating estimado:", e)
    if profile.get("summary"):
        profile["imported_at"] = datetime.now().isoformat(timespec="seconds")
        profile["matches_in_file"] = len(matches)
        profile["steamid"] = me
        db.set_setting(f"csstats_profile:{me}", json.dumps(profile, ensure_ascii=False))
    return {"ok": True, "new": new, "updated": updated, "merged": merged, "total": len(matches),
            "message": f"csstats: {new} partidas nuevas, {merged} unidas a tus demos, {updated} actualizadas "
                       f"({len(matches)} en el archivo)"}
