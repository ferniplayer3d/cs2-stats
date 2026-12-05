"""Textos de la interfaz que aún no tienen traducción en static/lang/en.json.

Busca en static/*.js e index.html los textos visibles en español (cadenas, plantillas con ${...} -> {0},
{1}…, title/placeholder/aria-label) y lista los que no están en el diccionario:
    python tools/i18n_faltan.py            -> los escribe en pantalla
Se traducen añadiéndolos a static/lang/en.json («texto en español»: «texto en inglés»). Los textos que crea
el servidor (Python) y los que no tienen pistas de ser español (una palabra suelta) hay que buscarlos a mano:
en la app en inglés, I18N.missing() en la consola lista los que ha visto sin traducir.
"""

import re, json, sys, pathlib
root = pathlib.Path(__file__).resolve().parent.parent / "static"
files = sorted(root.glob("*.js")) + [root / "index.html"]
SP = re.compile(r"[áéíóúñ¿¡ÁÉÍÓÚÑü]|\b(de|la|el|los|las|en|con|por|para|una?|que|sin|tus?|del|al|se|es|no|y|o|más|ya|hay|cada|partidas?|ronda|rondas|bajas?|ganada|perdida|empate|muertes?|jugador(es)?|sección|mapa|mapas|arma|armas|demo|demos|todo|todas?|ver|abrir|cerrar|guardar|elegir|cargando|calculando|buscar)\b", re.I)
CODE = re.compile(r"^[\w\-.#:\[\]=>\s*,()/'\"]*$")
def lits(src):
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith("//", i) and (i == 0 or src[i-1] != ":"):
            j = src.find("\n", i); i = n if j < 0 else j; continue
        if src.startswith("/*", i):
            j = src.find("*/", i); i = n if j < 0 else j + 2; continue
        if c in "'\"":
            j = i + 1; buf = []
            while j < n and src[j] != c:
                if src[j] == "\\": buf.append(src[j+1]); j += 2; continue
                if src[j] == "\n": break
                buf.append(src[j]); j += 1
            yield "".join(buf); i = j + 1; continue
        if c == "`":
            # template, con ${} anidados
            j = i + 1; buf = []; k = 0
            while j < n and src[j] != "`":
                if src[j] == "\\": buf.append(src[j+1]); j += 2; continue
                if src.startswith("${", j):
                    depth = 1; s0 = j + 2; j += 2
                    while j < n and depth:
                        if src[j] == "{": depth += 1
                        elif src[j] == "}": depth -= 1
                        elif src[j] == "`":   # plantilla anidada: saltarla entera (se procesa aparte)
                            m = j + 1; d2 = 0
                            while m < n:
                                if src[m] == "\\": m += 2; continue
                                if src.startswith("${", m): d2 += 1
                                elif src[m] == "}" and d2: d2 -= 1
                                elif src[m] == "`" and not d2: break
                                m += 1
                            j = m
                        j += 1
                    inner = src[s0:j-1]
                    yield from lits(inner)
                    buf.append("\x00"); continue
                buf.append(src[j]); j += 1
            yield "".join(buf); i = j + 1; continue
        i += 1
out = {}
def add(s, f):
    s = re.sub(r"\s+", " ", s).strip()
    if not s or len(s) < 2 or not re.search(r"[a-záéíóúñ]{2}", s, re.I): return
    if "\x00" in s:
        k = 0
        def rep(m):
            nonlocal k; k += 1; return "{%d}" % (k - 1)
        s = re.sub("\x00", rep, s)
    if not SP.search(s): return
    if s.startswith("//") or re.search(r"[;{}]\s*$|=>|const |\.style\.|\(\)", s) and not re.search(r"\{\d\}", s.replace("{0}","")): return
    out.setdefault(s, set()).add(f)
ATTR = re.compile(r"""\b(title|placeholder|aria-label|alt|data-tip)=["']([^"']*)["']""")
for f in files:
    src = f.read_text(encoding="utf-8")
    pieces = [src] if f.suffix == ".html" else list(lits(src))
    if f.suffix == ".html":
        src2 = re.sub(r"<script>.*?</script>|<style>.*?</style>", "", src, flags=re.S)
        pieces = [src2] + list(lits("".join(re.findall(r"<script>(.*?)</script>", src, re.S))))
    for p in pieces:
        for m in ATTR.finditer(p): add(m.group(2), f.name)
        p2 = ATTR.sub("", p)
        for seg in re.split(r"<[^<>]*>", p2):
            for line in seg.split("\n"):
                add(line, f.name)
dic = json.loads((root / "lang" / "en.json").read_text(encoding="utf-8"))
known = {re.sub(r"\s+", " ", k).strip() for k in dic} | set(dic.values())
falta = sorted(k for k in out if k not in known)
sys.stdout.reconfigure(encoding="utf-8")
for k in falta:
    print(f"{k}	({', '.join(sorted(out[k]))})")
print(f"-- {len(falta)} sin traducir de {len(out)}", file=sys.stderr)
