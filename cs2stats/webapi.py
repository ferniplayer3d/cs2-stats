"""Steam Web API: códigos de tus partidas (share codes) de CS2.

Necesita tres datos que generas tú en Steam (se guardan solo en tu PC):
- Clave de la Steam Web API: https://steamcommunity.com/dev/apikey
- Código de autenticación de partidas + código de tu última partida:
  https://help.steampowered.com/es/wizard/HelpWithGameIssue/?appid=730&issueid=128
"""
import json
import urllib.error
import urllib.parse
import urllib.request

DICT = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789"
API = "https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1"


def decode_sharecode(code):
    """'CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx' -> (matchid, outcomeid, token)."""
    chars = code.strip().replace("CSGO-", "").replace("-", "")
    big = 0
    for c in reversed(chars):
        big = big * len(DICT) + DICT.index(c)
    b = big.to_bytes(18, "big")
    return int.from_bytes(b[0:8], "little"), int.from_bytes(b[8:16], "little"), int.from_bytes(b[16:18], "little")


def encode_sharecode(matchid, outcomeid, token):
    """(matchid, reservationid, tv_port) -> 'CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx' (lo inverso de decode)."""
    big = int.from_bytes(int(matchid).to_bytes(8, "little") + int(outcomeid).to_bytes(8, "little")
                         + int(token).to_bytes(2, "little"), "big")
    chars = []
    for _ in range(25):
        big, r = divmod(big, len(DICT))
        chars.append(DICT[r])
    s = "".join(chars)
    return "CSGO-" + "-".join(s[i:i + 5] for i in range(0, 25, 5))


def valid_sharecode(code):
    c = (code or "").strip()
    return c.startswith("CSGO-") and len(c) == 34 and all(ch in DICT for ch in c[5:].replace("-", ""))


def next_code(key, steamid, auth, known):
    """Devuelve el código de la partida siguiente a `known`, o None si no hay más."""
    q = urllib.parse.urlencode({"key": key, "steamid": steamid, "steamidkey": auth, "knowncode": known})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "cs2stats-local"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise ValueError("Steam rechazó la clave de la Web API o el código de autenticación") from None
        if e.code == 412:
            raise ValueError("El código de partida conocido no es válido para tu cuenta") from None
        if e.code == 202:
            return None
        raise
    code = (data.get("result") or {}).get("nextcode")
    return code if code and code != "n/a" else None


def new_codes(key, steamid, auth, known, limit=50):
    """Todos los códigos posteriores a `known` (en orden)."""
    out = []
    cur = known
    while len(out) < limit:
        nxt = next_code(key, steamid, auth, cur)
        if not nxt:
            break
        out.append(nxt)
        cur = nxt
    return out
