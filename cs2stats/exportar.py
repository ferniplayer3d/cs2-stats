"""Exportar tus datos: partidas, marcador de los 10, rondas, armas, jugadas e inventario.

Tres formatos:
- Excel (.xlsx): una hoja por cada cosa, con los números como números (se abre bien en Excel en español,
  sin líos de comas y puntos y comas). Se escribe a mano (un .xlsx es un zip con XML): no hace falta
  ninguna librería.
- CSV: un .zip con un .csv por cada cosa (UTF-8, separado por comas: para otras herramientas).
- JSON: un archivo con todo, con los nombres de columna de la base de datos (para programar).

Se puede exportar todo o solo lo que dejan ver los filtros (modo, mapa, últimas N partidas). Se guarda en la
carpeta de exportaciones (Configuración → Archivos guardados), con el «Guardar como» si está activado.
"""
import csv
import io
import json
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

from . import db
from .i18n import t
from .version import VERSION as APP_VERSION

SETS = ("partidas", "jugadores", "rondas", "armas", "jugadas", "inventario")
SET_LABEL = {"partidas": "Partidas", "jugadores": "Marcador de los 10", "rondas": "Rondas", "armas": "Armas",
             "jugadas": "Jugadas", "inventario": "Inventario"}
MODE = {"premier": "Premier", "competitive": "Competitivo", "wingman": "Wingman", "casual": "Casual",
        "deathmatch": "Deathmatch", "faceit": "FACEIT"}


def _pct(a, b, nd=1):
    return round(100 * a / b, nd) if a is not None and b else None


def _r(v, nd=2):
    return round(v, nd) if isinstance(v, (int, float)) else v


# ---------------------------------------------------------------- tablas (cabecera, filas)
def _partidas(where, args):
    rows = db.q(f"SELECT * FROM matches WHERE {where} ORDER BY played_at", args)
    cols = [("id", "ID"), ("played_at", "Fecha"), ("map", "Mapa"), ("mode", "Modo"), ("source", "Fuente"),
            ("result", "Resultado"), ("my_score", "Tus rondas"), ("enemy_score", "Rondas rivales"), ("rounds", "Rondas"),
            ("kills", "Bajas"), ("deaths", "Muertes"), ("assists", "Asistencias"), ("kd", "K/D"), ("adr", "ADR"),
            ("hs_pct", "HS %"), ("kast_pct", "KAST %"), ("rating", "Rating"), ("rating_est", "Rating estimado"),
            ("mvps", "MVP"), ("k2", "2K"), ("k3", "3K"), ("k4", "4K"), ("k5", "5K"), ("opening_kills", "Primeras bajas"),
            ("opening_deaths", "Primeras muertes"), ("utility_damage", "Daño con granadas"),
            ("enemies_flashed", "Rivales cegados"), ("premier_old", "Premier antes"), ("premier_new", "Premier después"),
            ("faceit_elo", "Elo FACEIT"), ("faceit_delta", "Cambio de elo"), ("minutes", "Minutos"),
            ("demo", "Con demo"), ("has_banned", "Con un baneado")]
    out = []
    for m in rows:
        n = m["rounds"] or ((m["my_score"] or 0) + (m["enemy_score"] or 0)) or None
        mins = None
        if m["played_at"] and m["ended_at"]:
            try:
                mins = round((datetime.fromisoformat(m["ended_at"]) - datetime.fromisoformat(m["played_at"])).total_seconds() / 60)
                mins = mins if 0 < mins < 300 else None
            except ValueError:
                pass
        out.append({**m, "mode": MODE.get(m["mode"], m["mode"]),
                    "kd": _r(m["kills"] / m["deaths"]) if m["deaths"] else None,
                    "adr": _r(m["damage"] / n, 1) if m["damage"] is not None and n else None,
                    "hs_pct": _pct(m["hs_kills"], m["kills"]), "kast_pct": _pct(m["kast_rounds"], n),
                    "rating": _r(m["rating"]), "rating_est": _r(m["rating_est"]), "minutes": mins,
                    "demo": 1 if m["demo_file"] else 0, "has_banned": 1 if m["has_banned"] else 0})
    return cols, out


def _ids(where, args):
    return [r["id"] for r in db.q(f"SELECT id FROM matches WHERE {where}", args)]


def _in(ids):
    return ",".join(str(int(i)) for i in ids) or "NULL"


def _jugadores(where, args):
    ids = _ids(where, args)
    rows = db.q(f"""SELECT p.*, m.played_at, m.map FROM match_players p JOIN matches m ON m.id = p.match_id
                    WHERE p.match_id IN ({_in(ids)}) ORDER BY m.played_at, p.match_id, p.my_team DESC, p.rating DESC""")
    cols = [("match_id", "ID partida"), ("played_at", "Fecha"), ("map", "Mapa"), ("steamid", "SteamID"), ("name", "Nombre"),
            ("is_me", "Tú"), ("my_team", "Tu equipo"), ("kills", "Bajas"), ("deaths", "Muertes"), ("assists", "Asistencias"),
            ("hs_kills", "Bajas a la cabeza"), ("damage", "Daño"), ("adr", "ADR"), ("kast", "KAST %"), ("rating", "Rating"),
            ("mvps", "MVP"), ("premier", "Premier"), ("k2", "2K"), ("k3", "3K"), ("k4", "4K"), ("k5", "5K")]
    return cols, [{**r, "adr": _r(r["adr"], 1), "kast": _r(r["kast"], 1), "rating": _r(r["rating"])} for r in rows]


def _rondas(where, args):
    ids = _ids(where, args)
    rows = db.q(f"""SELECT r.*, m.played_at, m.map FROM rounds r JOIN matches m ON m.id = r.match_id
                    WHERE r.match_id IN ({_in(ids)}) ORDER BY m.played_at, r.match_id, r.num""")
    cols = [("match_id", "ID partida"), ("played_at", "Fecha"), ("map", "Mapa"), ("num", "Ronda"), ("my_side", "Tu lado"),
            ("winner_side", "Ganador"), ("won", "Ganada"), ("kills", "Tus bajas"), ("hs", "A la cabeza"),
            ("damage", "Tu daño"), ("died", "Moriste"), ("reason", "Cómo acabó"), ("my_equip", "Tu equipo ($)"),
            ("team_equip", "Media de tu equipo ($)"), ("enemy_equip", "Media rival ($)")]
    return cols, rows


def _armas(where, args):
    ids = _ids(where, args)
    rows = db.q(f"""SELECT w.*, m.played_at, m.map FROM weapon_kills w JOIN matches m ON m.id = w.match_id
                    WHERE w.match_id IN ({_in(ids)}) ORDER BY m.played_at, w.match_id, w.kills DESC""")
    cols = [("match_id", "ID partida"), ("played_at", "Fecha"), ("map", "Mapa"), ("weapon", "Arma"), ("kills", "Bajas"),
            ("hs", "A la cabeza"), ("shots", "Disparos"), ("hits", "Impactos"), ("acc", "Precisión %")]
    return cols, [{**r, "acc": _pct(r["hits"], r["shots"])} for r in rows]


def _jugadas(where, args):
    from . import jugadas
    res = jugadas.search(where, args, {"who": "me", "sort": "recent", "limit": 1000000, "nocap": True})
    cols = [("match_id", "ID partida"), ("played_at", "Fecha"), ("map", "Mapa"), ("round", "Ronda"), ("side", "Lado"),
            ("big", "Jugada"), ("kills", "Bajas"), ("hs", "A la cabeza"), ("won", "Ronda ganada"), ("tags_txt", "Detalles"),
            ("weapons_txt", "Armas"), ("econ", "Compra"), ("score", "Puntuación")]
    return cols, [{**x, "won": 1 if x["won"] else 0, "tags_txt": ", ".join(x["tags"]), "weapons_txt": ", ".join(x["weapons"])}
                  for x in res["items"]]


def _inventario(where, args):
    rows = db.q("SELECT at, total_eur, priced, items FROM inventory_snapshots ORDER BY at")
    cols = [("at", "Fecha"), ("total_eur", "Valor (€)"), ("items", "Objetos"), ("priced", "Objetos con precio")]
    return cols, [{**r, "total_eur": _r(r["total_eur"])} for r in rows]


BUILD = {"partidas": _partidas, "jugadores": _jugadores, "rondas": _rondas, "armas": _armas, "jugadas": _jugadas,
         "inventario": _inventario}


def tables(sets, where="status='finished'", args=()):
    return {s: BUILD[s](where, args) for s in sets if s in BUILD}


def counts(where="status='finished'", args=()):
    """Cuántas filas tendría cada cosa (para la página)."""
    ids = _ids(where, args)
    q1 = lambda sql: (db.q(sql) or [{"n": 0}])[0]["n"]
    return {"partidas": len(ids),
            "jugadores": q1(f"SELECT COUNT(*) n FROM match_players WHERE match_id IN ({_in(ids)})"),
            "rondas": q1(f"SELECT COUNT(*) n FROM rounds WHERE match_id IN ({_in(ids)})"),
            "armas": q1(f"SELECT COUNT(*) n FROM weapon_kills WHERE match_id IN ({_in(ids)})"),
            "jugadas": None,
            "inventario": q1("SELECT COUNT(*) n FROM inventory_snapshots")}


# ---------------------------------------------------------------- formatos
DATE_COLS = {"played_at", "at"}
BOOL_COLS = {"is_me", "my_team", "won", "died", "demo", "has_banned"}
RESULT = {"W": "Victoria", "L": "Derrota", "T": "Empate"}
SIDE_ECON = {"pistol": "Pistolas", "eco": "Eco", "force": "Media compra", "full": "Compra completa"}


def _human(k, v):
    """Excel y CSV: valores para leer (Mirage, Victoria, Sí…). El JSON se queda con los de la base de datos."""
    if v is None:
        return None
    if k == "map" and isinstance(v, str):
        return v.split("_", 1)[-1].replace("_", " ").title() if v[:3] in ("de_", "cs_", "ar_") else v
    if k == "result":
        return t(RESULT.get(v, v))
    if k == "econ":
        return t(SIDE_ECON.get(v, v))
    if k in BOOL_COLS:
        return t("Sí") if v else t("No")
    return v


def _serial(v):
    """Fecha ISO → número de fecha de Excel (días desde 1899-12-30)."""
    try:
        d = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return round((d - datetime(1899, 12, 30)).total_seconds() / 86400, 6)


def _xlsx(tabs):
    """Un .xlsx mínimo: una hoja por tabla, cabecera en negrita y fija, columnas con ancho a la medida."""
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    def cell(ref, v, style=0, key=None):
        if key in DATE_COLS and v:
            n = _serial(v)
            if n is not None:
                v, style = n, 2
        elif key:
            v = _human(key, v)
        st = f' s="{style}"' if style else ""
        if v is None or v == "":
            return ""
        if isinstance(v, bool):
            v = int(v)
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"{st}><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"{st}><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'

    sheets = []
    for name, (cols, rows) in tabs.items():
        widths = [16 if k in DATE_COLS else
                  max(len(t(h)), *(len(str(_human(k, r.get(k)) if r.get(k) is not None else "")) for r in rows[:500])) if rows else len(t(h))
                  for k, h in cols]
        xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
               '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>',
               "<cols>" + "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(max(w, 6) + 2, 60)}" customWidth="1"/>'
                                  for i, w in enumerate(widths)) + "</cols><sheetData>"]
        xml.append('<row r="1">' + "".join(cell(f"{col(i)}1", t(h), 1) for i, (_, h) in enumerate(cols)) + "</row>")
        for n, r in enumerate(rows, start=2):
            xml.append(f'<row r="{n}">' + "".join(cell(f"{col(i)}{n}", r.get(k), key=k) for i, (k, _) in enumerate(cols)) + "</row>")
        xml.append("</sheetData>")
        if rows:
            xml.append(f'<autoFilter ref="A1:{col(len(cols) - 1)}{len(rows) + 1}"/>')
        xml.append("</worksheet>")
        sheets.append((t(SET_LABEL[name])[:31], "".join(xml)))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(len(sheets))) + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (n, _) in enumerate(sheets))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                             for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FF7B2FD0"/><bgColor indexed="64"/></patternFill></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
                   '<xf numFmtId="22" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
                   '</styleSheet>')
        for i, (_, xml) in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", xml)
    return buf.getvalue()


def _csvzip(tabs):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (cols, rows) in tabs.items():
            s = io.StringIO()
            w = csv.writer(s)
            w.writerow([t(h) for _, h in cols])
            for r in rows:
                w.writerow(["" if r.get(k) is None else _human(k, r.get(k)) for k, _ in cols])
            z.writestr(f"{name}.csv", "﻿" + s.getvalue())
    return buf.getvalue()


def _json(tabs):
    data = {"app": "CS2 STATS", "version": APP_VERSION, "exported_at": datetime.now().isoformat(timespec="seconds"),
            **{name: [{k: r.get(k) for k, _ in cols} for r in rows] for name, (cols, rows) in tabs.items()}}
    return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")


EXT = {"xlsx": ".xlsx", "csv": ".zip", "json": ".json"}


def build(fmt, sets, where="status='finished'", args=()):
    """(bytes, nombre de archivo propuesto)."""
    sets = [s for s in sets if s in BUILD] or list(SETS)
    tabs = tables(sets, where, args)
    data = {"xlsx": _xlsx, "csv": _csvzip, "json": _json}[fmt if fmt in EXT else "xlsx"](tabs)
    return data, f"cs2-stats-{datetime.now():%Y-%m-%d}{EXT.get(fmt, '.xlsx')}"
