"""Traducción inglés -> español sin internet (modelo OPUS-MT de Argos Translate con CTranslate2).

El modelo (~80 MB) vive en data/models/en_es; si falta se descarga una vez del índice oficial de Argos.
Cada texto traducido se guarda en la tabla `translations` para no repetir trabajo.
"""
import hashlib
import html
import io
import re
import threading
import urllib.request
import zipfile

from . import db
from .config import DATA_DIR

MODEL_DIR = DATA_DIR / "models" / "en_es"
MODEL_URL = "https://argos-net.com/v1/translate-en_es-1_0.argosmodel"
_lock = threading.Lock()
_model = None

db.ex("CREATE TABLE IF NOT EXISTS translations (h TEXT PRIMARY KEY, src TEXT, es TEXT)")

# Jerga de CS2 que el modelo genérico traduce mal: se ajusta antes (inglés) y después (español)
PRE = [
    (r"\bwall ?bangs?\b", "wallbang"), (r"\bbomb ?sites? ([AB])\b", r"site \1"), (r"\bbombsites?\b", "bomb site"),
    (r"\bone[- ]way smokes?\b", "one-way smoke"), (r"\bpixel ?walks?\b", "pixel walk"),
    (r"\bexploit spots?\b", "exploit"), (r"\bboosts\b", "boost spots"), (r"\bwalkable ledges\b", "ledges you could walk on"),
    (r"^Fixed\b", "We fixed"), (r"^Fixes for\b", "We fixed issues with"), (r"^Added\b", "We added"),
    (r"^Removed\b", "We removed"), (r"^Updated\b", "We updated"), (r"^Improved\b", "We improved"),
]
POST = [
    (r"\bpared bang\b|\bbang de pared\b|\bpared de bang\b", "wallbang"), (r"\bwallbangs? malos\b", "wallbangs incorrectos"),
    (r"\bsitio (?:de la )?bomba\b", "zona de bomba"), (r"\bsitio ([AB])\b", r"zona \1"),
    (r"\bGranadas? de humo\b", "Smoke"), (r"\bcóctel molotov\b", "molotov"),
    (r"\bmapa de piscina\b|\bpiscina de mapas?\b", "grupo de mapas"),
    (r"\bguiones\b", "salientes"), (r"\b(?:varias|algunas) lagunas\b", "varios huecos"), (r"\blagunas\b", "huecos"), (r"\bpuntos de impulso\b", "boosts"),
    (r"\balgunas salientes\b", "algunos salientes"), (r"\bmalos boosts\b", "boosts indebidos"),
    (r"^Arreglamos\b", "Corregimos"), (r"\bel zona\b", "la zona"), (r"\bWallbang", "wallbang"),
    (r"^Arreglado\b", "Corregido"), (r"^Arreglados?\b", "Corregido"), (r"^Fijo\b", "Corregido"), (r"^Fija\b", "Corregida"),
    (r"\bEscáner de rayos X\b|\bX-Ray Scanner\b", "Escáner de rayos X"),
]
# Nombres de mapas: si están en el original, se deshacen sus "traducciones"
MAPS = {
    "Cobblestone": r"adoqu[ií]n(?:es)?|empedrado", "Inferno": r"infierno", "Train": r"tren", "Ancient": r"antigu[oa]s?",
    "Office": r"oficina", "Italy": r"italia", "Overpass": r"paso (?:elevado|superior)", "Vertigo": r"v[ée]rtigo",
    "Mirage": r"espejismo", "Dust II": r"polvo ii", "Dust2": r"polvo ?2", "Agency": r"agencia", "Lake": r"lago",
    "Nuke": r"nuclear", "Anubis": r"anubis", "Basalt": r"basalto", "Mills": r"molinos", "Palais": r"palacio",
    "Brewery": r"cervecer[ií]a", "Grail": r"grial", "Sanctum": r"santuario", "Shoots": r"brotes|disparos",
    "Thera": r"thera", "Memento": r"memento", "Jura": r"jura", "Edin": r"edin", "Assembly": r"asamblea",
    "Rooftop": r"azotea", "Major": r"mayor|más grande|principal", "Premier": r"primer ministro|estreno", "Transit": r"tr[áa]nsito", "Golden": r"dorad[oa]", "Pool Day": r"d[ií]a de piscina",
}
COMMON = set("""the a an to of and or in on at for with from by is are new now available road way welcome
introducing introduces meet coming soon here update updates notes release collection collections case cases
capsule capsules champions champion final finals season seasons pass operation event events returns return
community winners winner tournament team teams pick'em pickem stickers sticker souvenir souvenirs armory map
maps mode modes game games week weeks day days year years love story end begins begin starts start more all
your our out back home world first last next big small""".split())
TITLES = {r"^Counter-Strike 2 Update$": "Actualización de Counter-Strike 2",
          r"^Counter-Strike 2 Update (\d+)$": r"Actualización de Counter-Strike 2 (\1)",
          r"^Release Notes for (.+)$": r"Notas de la versión del \1"}


def ensure_model():
    if (MODEL_DIR / "model" / "model.bin").exists():
        return True
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "argos-translate"})
    data = urllib.request.urlopen(req, timeout=600).read()
    out = MODEL_DIR.parent.resolve()
    out.mkdir(parents=True, exist_ok=True)
    z = zipfile.ZipFile(io.BytesIO(data))
    for n in z.namelist():
        if not str((out / n).resolve()).startswith(str(out)):
            raise ValueError("Paquete de traducción no válido")
    z.extractall(out)
    return True


def _load():
    global _model
    if _model is None:
        from . import optlibs
        optlibs.ensure("translator")      # en la versión instalada se descargan la primera vez
        import ctranslate2
        import sentencepiece as spm
        ensure_model()
        _model = (ctranslate2.Translator(str(MODEL_DIR / "model"), device="cpu", inter_threads=1, intra_threads=4),
                  spm.SentencePieceProcessor(model_file=str(MODEL_DIR / "sentencepiece.model")))
    return _model


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text) if s.strip()]


def _key(s):
    return hashlib.sha1(s.encode()).hexdigest()


def translate_many(texts):
    """Lista de textos en inglés -> lista en español (con caché)."""
    out, todo = {}, []
    for t in set(texts):
        if not re.search(r"[A-Za-z]{2}", t):
            out[t] = t
            continue
        r = db.q1("SELECT es FROM translations WHERE h=?", (_key(t),))
        if r:
            out[t] = r["es"]
        else:
            todo.append(t)
    if todo:
        with _lock:
            tr, sp = _load()
            for t in todo:
                pre = t
                for a, b in PRE:
                    pre = re.sub(a, b, pre, flags=re.I)
                sents = _sentences(pre) or [pre]
                res = tr.translate_batch([sp.encode(s, out_type=str) for s in sents], beam_size=3,
                                         max_batch_size=32, max_decoding_length=256)
                es = html.unescape(" ".join(sp.decode(r.hypotheses[0]) for r in res))
                for a, b in POST:
                    es = re.sub(a, b, es, flags=re.I)
                for name, wrong in MAPS.items():
                    if re.search(rf"\b{re.escape(name)}\b", t):
                        es = re.sub(rf"\b(?:{wrong})\b", name, es, flags=re.I)
                out[t] = es
                db.ex("INSERT OR REPLACE INTO translations (h, src, es) VALUES (?,?,?)", (_key(t), t, es))
    return [out[t] for t in texts]


def title(t):
    for a, b in TITLES.items():
        if re.match(a, t or ""):
            return re.sub(a, b, t)
    if not t:
        return t
    es = translate_many([t])[0]
    if es.strip() == t.strip():
        # Títulos En Mayúsculas: el modelo a veces los deja en inglés; se bajan las palabras comunes
        t2 = " ".join(w.lower() if i and w.lower().strip(":,!?") in COMMON else w for i, w in enumerate(t.split()))
        es = translate_many([t2])[0]
        es = es[:1].upper() + es[1:]
    return es


def translate_html(body):
    """Traduce el texto de un HTML sencillo (el de las noticias) sin tocar etiquetas ni los <h4> de sección."""
    parts = re.split(r"(<[^>]+>)", body)
    idx, texts, in_h4 = [], [], False
    for i, p in enumerate(parts):
        if p.startswith("<"):
            low = p.lower()
            in_h4 = True if low.startswith("<h4") else False if low.startswith("</h4") else in_h4
            continue
        raw = html.unescape(p).strip()
        if raw and not in_h4 and re.search(r"[A-Za-z]{2}", raw) and not raw.startswith("http"):
            idx.append(i)
            texts.append(raw)
    for i, es in zip(idx, translate_many(texts)):
        p = parts[i]
        lead, trail = p[:len(p) - len(p.lstrip())], p[len(p.rstrip()):]
        parts[i] = lead + html.escape(es, quote=False) + trail
    return "".join(parts)
